const DIALO_PASSWORD_PENDING: &str = "DialoPasswordPending";

fn dialo_enrollment_message(text: &str, style: UINT) -> c_int {
    let text = wide_string(text);
    let title = wide_string(&crate::get_display_name());
    // Unlike the generic output dialog, this does not copy to the clipboard
    // or honor environment variables that redirect its text to a file.
    unsafe { MessageBoxW(null_mut(), text.as_ptr(), title.as_ptr(), style | MB_SETFOREGROUND) }
}

fn confirm_dialo_enrollment() -> bool {
    dialo_enrollment_message(
        "Deseja ativar o acesso remoto com senha permanente neste computador? \
         Continue se o responsável pelo computador autorizou esse acesso.",
        MB_YESNO | MB_DEFBUTTON2 | MB_ICONQUESTION,
    ) == IDYES
}

fn dialo_enrollment_is_pending(subkey: &str) -> bool {
    RegKey::predef(HKEY_LOCAL_MACHINE)
        .open_subkey(subkey.trim_start_matches(HKLM_PREFIX))
        .and_then(|key| key.get_value::<u32, _>(DIALO_PASSWORD_PENDING))
        .ok()
        == Some(1)
}

pub(crate) fn complete_dialo_enrollment(show_dialog: bool) -> ResultType<()> {
    use windows::Win32::{
        Storage::FileSystem::{GetFileType, FILE_TYPE_PIPE},
        System::Console::{GetStdHandle, STD_OUTPUT_HANDLE},
    };

    let (subkey, _, _, exe) = get_install_info();
    if (!is_elevated(None)? && !is_root())
        || fs::canonicalize(std::env::current_exe()?)? != fs::canonicalize(exe)?
    {
        bail!("An installed client and administrator privileges are required");
    }
    if !show_dialog {
        let handle = unsafe { GetStdHandle(STD_OUTPUT_HANDLE) }?;
        if unsafe { GetFileType(handle) } != FILE_TYPE_PIPE {
            bail!("The caller must capture the result through a pipe");
        }
    }
    let key = RegKey::predef(HKEY_LOCAL_MACHINE).open_subkey_with_flags(
        subkey.trim_start_matches(HKLM_PREFIX),
        KEY_QUERY_VALUE | KEY_SET_VALUE,
    )?;
    if key.get_value::<u32, _>(DIALO_PASSWORD_PENDING).ok() != Some(1) {
        if !show_dialog {
            writeln!(io::stdout().lock(), "DIALO_PASSWORD_EXISTS")?;
        }
        return Ok(());
    }
    let (id, password) = apply_dialo_enrollment(&key)?;
    if show_dialog {
        dialo_enrollment_message(
            &format!(
                "Guarde estes dados no cofre da equipe antes de fechar esta janela.\r\n\r\n\
                 ID RustDesk: {id}\r\nSenha permanente: {password}"
            ),
            MB_OK | MB_ICONINFORMATION,
        );
    } else {
        writeln!(io::stdout().lock(), "DIALO_PASSWORD_CREATED {id} {password}")?;
    }
    Ok(())
}

fn apply_dialo_enrollment(key: &RegKey) -> ResultType<(String, String)> {
    use hbb_common::rand::{rngs::OsRng, RngCore as _};

    let deadline = Instant::now() + Duration::from_secs(45);
    let id = loop {
        if let Ok(Some(id)) = ipc::get_config("id") {
            if !id.is_empty() {
                break id;
            }
        }
        if Instant::now() >= deadline {
            bail!("The service has no usable device ID");
        }
        std::thread::sleep(Duration::from_millis(500));
    };
    let options = ipc::get_options();
    if Config::is_disable_change_permanent_password()
        || options.get("approve-mode").map(String::as_str) == Some("click")
        || options.get("verification-method").map(String::as_str) == Some("use-temporary-password")
    {
        bail!("The device's security settings do not permit password access");
    }

    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let mut random = [0u8; 9];
    OsRng
        .try_fill_bytes(&mut random)
        .map_err(|err| anyhow!("The Windows random generator failed: {err}"))?;
    let password: String = random
        .iter()
        .map(|byte| char::from(ALPHABET[usize::from(byte & 63)]))
        .collect();

    // Claim this installation before setting a password so two enrollment
    // processes cannot both disclose a different credential.
    key.delete_value(DIALO_PASSWORD_PENDING)?;
    if let Err(err) = ipc::set_permanent_password(password.clone()) {
        key.set_value(DIALO_PASSWORD_PENDING, &1u32)?;
        return Err(err);
    }
    Ok((id, password))
}

pub(crate) fn report_dialo_enrollment_error() {
    dialo_enrollment_message(
        "O Diálo Suporte foi instalado, mas o serviço não confirmou a senha permanente. \
         Revise Configurações → Segurança ou execute novamente o instalador.",
        MB_OK | MB_ICONWARNING,
    );
}
