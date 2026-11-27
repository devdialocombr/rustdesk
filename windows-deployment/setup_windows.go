package main

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	_ "embed"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed client.zip
var clientZip []byte

func main() {
	if showMessage("O Diálo Suporte vai configurar acesso remoto com senha permanente. Continue se o responsável pelo computador autorizou esse acesso.", 0x24) != 6 {
		return
	}
	credentials, err := install()
	if err != nil {
		showMessage(err.Error(), 0x10)
		os.Exit(1)
	}
	if credentials == nil {
		showMessage("Diálo Suporte está instalado. A senha permanente existente foi preservada.", 0x40)
		return
	}
	showMessage(fmt.Sprintf("Salve estes dados no cofre da equipe antes de fechar esta janela. A senha é exibida uma só vez.\r\n\r\nID RustDesk: %s\r\nSenha permanente: %s", credentials.id, credentials.password), 0x40)
}

func showMessage(message string, style uintptr) uintptr {
	box := syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
	body, _ := syscall.UTF16PtrFromString(message)
	title, _ := syscall.UTF16PtrFromString("Diálo Suporte")
	result, _, _ := box.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), style)
	return result
}

type deviceCredentials struct {
	id       string
	password string
}

func install() (*deviceCredentials, error) {
	programFiles := os.Getenv("ProgramFiles")
	if !filepath.IsAbs(programFiles) {
		return nil, errors.New("O Windows não informou a pasta Arquivos de Programas.")
	}
	// An exclusive Windows file handle prevents simultaneous enrollments on
	// the same computer. Keep the lock file empty.
	lockPath, _ := syscall.UTF16PtrFromString(filepath.Join(programFiles, ".dialo-suporte-install.lock"))
	lock, err := syscall.CreateFile(lockPath, syscall.GENERIC_WRITE, 0, nil, syscall.OPEN_ALWAYS, syscall.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return nil, errors.New("Não foi possível abrir a instalação. Feche outro instalador Diálo Suporte e confirme as permissões de administrador.")
	}
	defer syscall.CloseHandle(lock)

	staging, err := os.MkdirTemp(programFiles, "DialoSuporte-")
	if err != nil {
		return nil, fmt.Errorf("Não foi possível preparar a instalação. %w", err)
	}
	defer os.RemoveAll(staging)

	if err := extractClient(staging); err != nil {
		return nil, fmt.Errorf("Não foi possível extrair o Diálo Suporte. %w", err)
	}

	installedDir := filepath.Join(programFiles, "RustDesk")
	if err := checkInstalled(staging, installedDir); err != nil {
		installer := filepath.Join(staging, "rustdesk.exe")
		installResult, installErr := runClient(3*time.Minute, installer, "--silent-install")
		if strings.Contains(installResult, "existing MSI installation") {
			return nil, errors.New("Uma instalação anterior via MSI precisa ser removida pelo administrador antes de usar este EXE.")
		}
		if (installErr != nil && !errors.Is(installErr, exec.ErrWaitDelay)) || strings.Contains(installResult, "Failed with error:") {
			return nil, errors.New("A instalação do Diálo Suporte falhou. A senha permanente não foi configurada.")
		}
		// The upstream installer can return exit code 0 even on failure.
		if err := checkInstalled(staging, installedDir); err != nil {
			return nil, err
		}
	}
	return configurePassword(filepath.Join(installedDir, "rustdesk.exe"))
}

func extractClient(directory string) error {
	bundle, err := zip.NewReader(bytes.NewReader(clientZip), int64(len(clientZip)))
	if err != nil {
		return err
	}
	for _, entry := range bundle.File {
		if !fs.ValidPath(entry.Name) || strings.ContainsAny(entry.Name, `\:`) || !entry.Mode().IsRegular() {
			return errors.New("Arquivo inesperado no pacote de instalação.")
		}
		target := filepath.Join(directory, filepath.FromSlash(entry.Name))
		if err := os.MkdirAll(filepath.Dir(target), 0700); err != nil {
			return err
		}
		if err := extractFile(entry, target); err != nil {
			return err
		}
	}
	return nil
}

func extractFile(entry *zip.File, target string) error {
	source, err := entry.Open()
	if err != nil {
		return err
	}
	defer source.Close()
	output, err := os.OpenFile(target, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return err
	}
	_, copyErr := io.Copy(output, source)
	return errors.Join(copyErr, output.Close())
}

func checkInstalled(staging, installedDir string) error {
	for _, name := range []string{"rustdesk.exe", "librustdesk.dll"} {
		expected, err := fileDigest(filepath.Join(staging, name))
		if err != nil {
			return fmt.Errorf("O pacote do Diálo Suporte está incompleto. %w", err)
		}
		actual, err := fileDigest(filepath.Join(installedDir, name))
		if err != nil || actual != expected {
			return errors.New("Não foi possível verificar a instalação em Arquivos de Programas. A senha permanente não foi aplicada.")
		}
	}
	return nil
}

func fileDigest(path string) ([sha256.Size]byte, error) {
	input, err := os.Open(path)
	if err != nil {
		return [sha256.Size]byte{}, err
	}
	defer input.Close()
	digest := sha256.New()
	if _, err := io.Copy(digest, input); err != nil {
		return [sha256.Size]byte{}, err
	}
	var result [sha256.Size]byte
	copy(result[:], digest.Sum(nil))
	return result, nil
}

func runClient(timeout time.Duration, executable string, arguments ...string) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, executable, arguments...)
	cmd.Dir = filepath.Dir(executable)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
	cmd.WaitDelay = 2 * time.Second
	data, err := cmd.CombinedOutput()
	return string(data), err
}

func configurePassword(executable string) (*deviceCredentials, error) {
	deadline := time.Now().Add(60 * time.Second)
	for time.Now().Before(deadline) {
		result, _ := runClient(10*time.Second, executable, "--dialo-provision-password")
		for _, line := range strings.Split(result, "\n") {
			fields := strings.Fields(line)
			if len(fields) == 3 && fields[0] == "DIALO_PASSWORD_CREATED" && len(fields[2]) == 32 {
				return &deviceCredentials{id: fields[1], password: fields[2]}, nil
			}
			switch strings.TrimSpace(line) {
			case "DIALO_PASSWORD_EXISTS":
				return nil, nil
			case "DIALO_SECURITY_SETTINGS":
				return nil, errors.New("Os ajustes de segurança bloqueiam a senha permanente. Revise as permissões no Diálo Suporte.")
			}
		}
		time.Sleep(time.Second)
	}
	return nil, errors.New("O Diálo Suporte foi instalado, mas o serviço não confirmou a configuração. Verifique a senha em Configurações → Segurança.")
}
