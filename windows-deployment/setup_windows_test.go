package main

import (
	"encoding/hex"
	"os"
	"path/filepath"
	"testing"
)

func TestInstallationAndReinstall(t *testing.T) {
	installedDir := filepath.Join(os.Getenv("ProgramFiles"), "RustDesk")
	if _, err := os.Stat(installedDir); !os.IsNotExist(err) {
		t.Fatal("This integration test requires a clean, disposable Windows runner.")
	}
	credentials, err := install()
	if err != nil {
		t.Fatal(err)
	}
	if credentials == nil || credentials.id == "" {
		t.Fatal("The fresh installation did not return one-time enrollment data.")
	}
	if password, err := hex.DecodeString(credentials.password); err != nil || len(password) != 16 {
		t.Fatal("The installer did not provision a 128-bit credential.")
	}
	repeated, err := install()
	if err != nil {
		t.Fatal(err)
	}
	if repeated != nil {
		t.Fatal("Reinstalling generated a second credential.")
	}
}
