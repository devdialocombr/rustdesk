#[cfg(windows)]
fn provision_permanent_password() -> hbb_common::ResultType<()> {
    use std::io::Write as _;
    use windows::Win32::{
        Storage::FileSystem::{GetFileType, FILE_TYPE_PIPE},
        System::Console::{GetStdHandle, STD_OUTPUT_HANDLE},
    };

    if !crate::platform::is_installed() || !is_root() {
        hbb_common::bail!("An installed client and administrator privileges are required");
    }
    let output = unsafe { GetStdHandle(STD_OUTPUT_HANDLE) }?;
    if unsafe { GetFileType(output) } != FILE_TYPE_PIPE {
        hbb_common::bail!("The installer must capture the result through a pipe");
    }
    let mut stdout = std::io::stdout().lock();
    match crate::ipc::get_config("permanent-password-set")?.as_deref() {
        Some("Y") => {
            writeln!(stdout, "DIALO_PASSWORD_EXISTS")?;
            return Ok(());
        }
        Some("N") => {}
        _ => hbb_common::bail!("The service did not confirm its password state"),
    }
    let options = crate::ipc::get_options();
    if config::Config::is_disable_change_permanent_password()
        || options.get("approve-mode").map(String::as_str) == Some("click")
        || options.get("verification-method").map(String::as_str) == Some("use-temporary-password")
    {
        writeln!(stdout, "DIALO_SECURITY_SETTINGS")?;
        return Ok(());
    }

    let id = crate::ipc::get_config("id")?
        .filter(|id| {
            !id.is_empty()
                && id
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || b"-_".contains(&byte))
        })
        .ok_or_else(|| hbb_common::anyhow::anyhow!("The service has no usable device ID yet"))?;
    // Reuse the OS-backed random generator already used for local IPC secrets.
    let password = crate::ipc::generate_one_time_ipc_token()?[..32].to_owned();
    crate::ipc::set_permanent_password(password.clone())?;
    writeln!(stdout, "DIALO_PASSWORD_CREATED {id} {password}")?;
    Ok(())
}
