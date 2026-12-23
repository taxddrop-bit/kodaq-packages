use ring::{digest, signature};
use serde_json::{json, Value};
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    error::Error,
    fs,
    io::{self, Cursor, Read, Write},
    os::unix::fs::PermissionsExt,
    path::{Component, Path, PathBuf},
    time::Duration,
};

type Result<T> = std::result::Result<T, Box<dyn Error>>;
const REPO: &str = "https://github.com/taxddrop-bit/kodaq-packages/releases";
const LIMIT: u64 = 1024 * 1024 * 1024;
const PUBKEY: &[u8] = include_bytes!("../../catalog.der");

fn prefix() -> Result<PathBuf> {
    if let Ok(p) = env::var("PREFIX") {
        if !p.is_empty() {
            return Ok(PathBuf::from(p));
        }
    }
    Ok(PathBuf::from("/data/data/dev.kodaq/files/usr"))
}

fn db_dir(pfx: &Path) -> PathBuf {
    pfx.join("var/lib/kodaq")
}

const GREEN: &str = "\x1b[32m";
const CYAN: &str = "\x1b[36m";
const YELLOW: &str = "\x1b[33m";
const RED: &str = "\x1b[31m";
const DIM: &str = "\x1b[90m";
const BOLD: &str = "\x1b[1m";
const OFF: &str = "\x1b[0m";

fn bar(done: u64, total: u64) -> String {
    let filled = (done * 20 / total.max(1)).min(20) as usize;
    format!("{GREEN}{}{DIM}{}{OFF}", "━".repeat(filled), "━".repeat(20 - filled))
}

fn fetch(resource: &str) -> Result<Vec<u8>> {
    download(&format!("{REPO}/{resource}"))
}

fn download(url: &str) -> Result<Vec<u8>> {
    let config = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(900)))
        .https_only(true)
        .build();
    let mut response = ureq::Agent::new_with_config(config).get(url).call()?;
    let total: u64 = response
        .headers()
        .get("content-length")
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.parse().ok())
        .unwrap_or(0);
    let mut reader = response.body_mut().with_config().limit(LIMIT).reader();
    let show = !url.ends_with("index.json") && !url.ends_with("index.sig");
    let start = std::time::Instant::now();
    let (mut out, mut buf, mut last) = (Vec::new(), [0u8; 65536], u64::MAX);
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        out.extend_from_slice(&buf[..n]);
        if show && total > 0 {
            let pct = (out.len() as u64 * 100 / total).min(100);
            if pct != last {
                last = pct;
                let mib = out.len() as f64 / 1048576.0;
                let speed = mib / start.elapsed().as_secs_f64().max(0.1);
                eprint!(
                    "\r  {} {mib:.1}/{:.1} MB {RED}{speed:.1} MB/s{OFF}\x1b[K",
                    bar(out.len() as u64, total),
                    total as f64 / 1048576.0
                );
            }
        }
    }
    if show && total > 0 {
        eprintln!();
    }
    Ok(out)
}

fn verify(bytes: &[u8], sig: &[u8]) -> Result<Value> {
    signature::UnparsedPublicKey::new(&signature::RSA_PKCS1_2048_8192_SHA256, &PUBKEY[24..])
        .verify(bytes, sig)
        .map_err(|_| "Assinatura inválida")?;
    let index: Value = serde_json::from_slice(bytes)?;
    if index["schema"] != 1
        || index["abi"] != "arm64-v8a"
        || !index["packages"].is_object()
        || !valid(index["tag"].as_str().unwrap_or(""))
    {
        return Err("Catálogo incompatível".into());
    }
    Ok(index)
}

fn valid(name: &str) -> bool {
    !name.is_empty()
        && name.len() < 100
        && name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'-' || c == b'_' || c == b'.' || c == b'+')
}

fn validate_rel(path: &Path) -> Result<()> {
    if path.as_os_str().is_empty()
        || !path
            .components()
            .all(|c| matches!(c, Component::Normal(_)))
    {
        return Err(format!("Caminho de pacote inválido: {}", path.display()).into());
    }
    Ok(())
}

fn sha256_hex(data: &[u8]) -> String {
    digest::digest(&digest::SHA256, data)
        .as_ref()
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

fn verify_sha256(data: &[u8], expected: &str) -> Result<()> {
    if sha256_hex(data) != expected.to_ascii_lowercase() {
        return Err("SHA-256 inválido".into());
    }
    Ok(())
}

fn catalog(db: &Path, update: bool) -> Result<Value> {
    let cache = db.join("catalog");
    if update || !cache.exists() {
        let data = fetch("latest/download/index.json")?;
        let sig = fetch("latest/download/index.sig")?;
        let index = verify(&data, &sig)?;
        let temp = db.join("catalog.tmp");
        fs::write(&temp, [sig, data].concat())?;
        fs::rename(temp, cache)?;
        println!("{GREEN}✓{OFF} Índice atualizado {DIM}{}{OFF}", index["tag"].as_str().unwrap_or(""));
        return Ok(index);
    }
    let bytes = fs::read(cache)?;
    if bytes.len() <= 384 {
        return Err("Catálogo incompleto. Use kodaq update".into());
    }
    verify(&bytes[384..], &bytes[..384])
}

fn resolve(
    index: &Value,
    name: &str,
    stack: &mut BTreeSet<String>,
    out: &mut Vec<String>,
) -> Result<()> {
    if !valid(name) || !index["packages"][name].is_object() {
        return Err(format!("Pacote desconhecido: {name}. Consulte kodaq list").into());
    }
    if out.iter().any(|x| x == name) {
        return Ok(());
    }
    if !stack.insert(name.into()) {
        return Ok(()); // ciclo: já está na fila
    }
    for dep in index["packages"][name]["deps"]
        .as_array()
        .ok_or("Metadados inválidos")?
    {
        resolve(index, dep.as_str().ok_or("Nome inválido")?, stack, out)?;
    }
    stack.remove(name);
    out.push(name.to_owned());
    Ok(())
}

fn stage_extract(data: &[u8], stage: &Path, hash: &str) -> Result<Vec<String>> {
    verify_sha256(data, hash)?;
    if stage.exists() {
        fs::remove_dir_all(stage)?;
    }
    fs::create_dir_all(stage)?;
    let mut files = zip::ZipArchive::new(Cursor::new(data))?;
    let mut left = LIMIT;
    let mut symlinks = String::new();
    let mut recorded = Vec::new();

    for i in 0..files.len() {
        let mut f = files.by_index(i)?;
        let raw = f.name().trim_start_matches("./").to_owned();
        if raw.is_empty() || raw == "." {
            continue;
        }
        if raw == "SYMLINKS.txt" {
            f.read_to_string(&mut symlinks)?;
            continue;
        }
        let rel = Path::new(&raw);
        validate_rel(rel)?;
        if f.is_symlink() {
            return Err("Link simbólico direto não suportado no zip".into());
        }
        let dest = stage.join(rel);
        if f.is_dir() {
            fs::create_dir_all(&dest)?;
            continue;
        }
        if let Some(p) = dest.parent() {
            fs::create_dir_all(p)?;
        }
        let mut out = fs::File::create_new(&dest)?;
        let n = io::copy(&mut f.by_ref().take(left + 1), &mut out)?;
        drop(out);
        left = left.checked_sub(n).ok_or("Pacote acima do limite")?;
        let mode = f.unix_mode().unwrap_or_else(|| {
            if raw.starts_with("bin/") || raw.starts_with("libexec/") {
                0o755
            } else {
                0o644
            }
        });
        fs::set_permissions(&dest, fs::Permissions::from_mode(mode & 0o7777))?;
        recorded.push(raw);
    }

    for line in symlinks.lines() {
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        let (target, link_raw) = line
            .split_once('←')
            .ok_or("SYMLINKS.txt inválido")?;
        let link_clean = link_raw.trim_start_matches("./");
        let rel = Path::new(link_clean);
        validate_rel(rel)?;
        let link_path = stage.join(rel);
        if let Some(p) = link_path.parent() {
            fs::create_dir_all(p)?;
        }
        if link_path.symlink_metadata().is_ok() {
            let _ = fs::remove_file(&link_path);
        }
        std::os::unix::fs::symlink(target, &link_path)?;
        recorded.push(link_clean.to_owned());
    }

    Ok(recorded)
}

fn read_meta(db: &Path, name: &str) -> Option<Value> {
    let raw = fs::read_to_string(db.join(format!("{name}.meta"))).ok()?;
    serde_json::from_str(&raw).ok()
}

fn read_list(db: &Path, name: &str) -> Vec<String> {
    fs::read_to_string(db.join(format!("{name}.list")))
        .map(|s| s.lines().filter(|l| !l.is_empty()).map(str::to_owned).collect())
        .unwrap_or_default()
}

fn installed_map(db: &Path) -> Result<BTreeMap<String, Value>> {
    let mut map = BTreeMap::new();
    if !db.exists() {
        return Ok(map);
    }
    for entry in fs::read_dir(db)? {
        let path = entry?.path();
        if path.extension().and_then(|e| e.to_str()) == Some("meta") {
            if let Some(stem) = path.file_stem().and_then(|s| s.to_str()) {
                if valid(stem) {
                    if let Some(meta) = read_meta(db, stem) {
                        map.insert(stem.to_owned(), meta);
                    }
                }
            }
        }
    }
    Ok(map)
}

fn deploy_staged(pfx: &Path, db: &Path, name: &str, stage: &Path, files: &[String], meta: &Value) -> Result<()> {
    let prev_files: BTreeSet<String> = read_list(db, name).into_iter().collect();
    let new_files: BTreeSet<String> = files.iter().cloned().collect();

    for rel in files {
        let src = stage.join(rel);
        let dst = pfx.join(rel);
        if let Some(p) = dst.parent() {
            fs::create_dir_all(p)?;
        }
        if dst.symlink_metadata().is_ok() {
            fs::remove_file(&dst)?;
        }
        if fs::rename(&src, &dst).is_err() {
            if let Ok(target) = fs::read_link(&src) {
                std::os::unix::fs::symlink(target, &dst)?;
            } else {
                fs::copy(&src, &dst)?;
                let perms = fs::metadata(&src)?.permissions();
                fs::set_permissions(&dst, perms)?;
            }
        }
    }

    for old_rel in prev_files.difference(&new_files) {
        let old_path = pfx.join(old_rel);
        if old_path.symlink_metadata().is_ok() {
            let _ = fs::remove_file(&old_path);
        }
    }

    let list_tmp = db.join(format!("{name}.list.tmp"));
    let meta_tmp = db.join(format!("{name}.meta.tmp"));
    fs::write(&list_tmp, files.join("\n") + "\n")?;
    fs::write(&meta_tmp, serde_json::to_string_pretty(meta)? + "\n")?;
    fs::rename(list_tmp, db.join(format!("{name}.list")))?;
    fs::rename(meta_tmp, db.join(format!("{name}.meta")))?;
    let _ = fs::remove_dir_all(stage);
    Ok(())
}

fn install_one(pfx: &Path, db: &Path, index: &Value, name: &str) -> Result<()> {
    let package = &index["packages"][name];
    let hash = package["sha256"].as_str().ok_or("SHA ausente")?;
    let version = package["version"].as_str().ok_or("Versão ausente")?;
    let tag = index["tag"].as_str().unwrap();

    let file = package["file"].as_str().map(str::to_owned).unwrap_or_else(|| format!("{name}-arm64.zip"));
    if !valid(&file) {
        return Err("Nome de arquivo inválido".into());
    }
    println!("{CYAN}Baixando{OFF} {BOLD}{name}{OFF} {DIM}{version}{OFF}");
    let bytes = fetch(&format!("download/{tag}/{file}"))?;
    println!("  {YELLOW}Extraindo...{OFF}");
    let stage = db.join(format!(".stage-{name}"));
    let files = match stage_extract(&bytes, &stage, hash) {
        Ok(f) => f,
        Err(e) => {
            let _ = fs::remove_dir_all(&stage);
            return Err(e);
        }
    };
    let meta = json!({
        "version": version,
        "sha256": hash,
        "deps": package["deps"],
        "source": package["source"],
    });
    println!("  {YELLOW}Configurando...{OFF}");
    deploy_staged(pfx, db, name, &stage, &files, &meta)?;
    println!("  {GREEN}✓ Instalado{OFF} {DIM}({} arquivos){OFF}", files.len());
    Ok(())
}

fn remove_one(pfx: &Path, db: &Path, name: &str, force: bool) -> Result<()> {
    if !valid(name) || !db.join(format!("{name}.meta")).exists() {
        return Err(format!("Pacote não instalado: {name}").into());
    }
    let installed = installed_map(db)?;
    let mut dependents = Vec::new();
    for (other, meta) in &installed {
        if other == name {
            continue;
        }
        if let Some(deps) = meta["deps"].as_array() {
            if deps.iter().any(|d| d.as_str() == Some(name)) {
                dependents.push(other.clone());
            }
        }
    }
    if !dependents.is_empty() && !force {
        return Err(format!(
            "Não é possível remover {name}: exigido por {}",
            dependents.join(", ")
        )
        .into());
    }

    let files = read_list(db, name);
    for rel in &files {
        let p = Path::new(rel);
        if validate_rel(p).is_err() {
            continue;
        }
        let target = pfx.join(p);
        if target.symlink_metadata().is_ok() {
            let _ = fs::remove_file(&target);
        }
        let mut cur = target.parent();
        while let Some(dir) = cur {
            if dir == pfx || dir == db {
                break;
            }
            if fs::remove_dir(dir).is_err() {
                break;
            }
            cur = dir.parent();
        }
    }
    let _ = fs::remove_file(db.join(format!("{name}.list")));
    let _ = fs::remove_file(db.join(format!("{name}.meta")));
    println!("Removido {name}");
    Ok(())
}

fn run() -> Result<()> {
    let mut args = env::args().skip(1);
    let op = args.next().unwrap_or_default();
    if op == "fetch" {
        let url = args.next().ok_or("Use kodaq fetch URL_HTTPS arquivo")?;
        let name = args.next().ok_or("Informe o arquivo de destino")?;
        if !url.starts_with("https://") {
            return Err("Use HTTPS".into());
        }
        let bytes = download(&url)?;
        let mut f = fs::File::create_new(&name)?;
        f.write_all(&bytes)?;
        println!("{} bytes em {name}", bytes.len());
        return Ok(());
    }
    if !matches!(
        op.as_str(),
        "update" | "list" | "search" | "install" | "remove" | "uninstall" | "upgrade" | "installed" | "show"
    ) {
        println!(
            "Kodaq Packages • ARM64\n\
             kodaq update | list [--installed] | search NOME | show PACOTE\n\
             kodaq install PACOTE... | uninstall PACOTE... | upgrade"
        );
        return Ok(());
    }

    let pfx = prefix()?;
    let db = db_dir(&pfx);
    fs::create_dir_all(&db)?;
    let lock = fs::File::create(db.join(".lock"))?;
    lock.try_lock()?;

    let rest: Vec<String> = args.collect();
    if op == "installed" || (op == "list" && rest.iter().any(|a| a == "--installed")) {
        for (name, meta) in installed_map(&db)? {
            println!("{name} {}", meta["version"].as_str().unwrap_or(""));
        }
        return Ok(());
    }
    if op == "remove" || op == "uninstall" {
        let force = rest.iter().any(|a| a == "--force");
        let pkgs: Vec<&str> = rest.iter().filter(|a| *a != "--force").map(String::as_str).collect();
        if pkgs.is_empty() {
            return Err("Use kodaq uninstall PACOTE".into());
        }
        if pkgs.contains(&"kodaq-cli") {
            return Err("kodaq-cli é o próprio gerenciador e não pode ser removido".into());
        }
        for name in pkgs {
            remove_one(&pfx, &db, name, force)?;
        }
        return Ok(());
    }

    let index = catalog(&db, op == "update" || op == "upgrade")?;
    let mut targets = Vec::new();
    let mut stack = BTreeSet::new();
    match op.as_str() {
        "update" => return Ok(()),
        "install" => {
            for name in &rest {
                resolve(&index, name, &mut stack, &mut targets)?;
            }
            if targets.is_empty() {
                return Err("Use kodaq install PACOTE".into());
            }
        }
        "upgrade" => {
            for name in installed_map(&db)?.keys() {
                if index["packages"][name].is_object() {
                    resolve(&index, name, &mut stack, &mut targets)?;
                }
            }
        }
        "show" => {
            let key = rest.first().ok_or("Informe o pacote")?;
            resolve(&index, key, &mut stack, &mut targets)?;
            println!("{}", serde_json::to_string_pretty(&index["packages"][key])?);
            return Ok(());
        }
        _ => {
            let query = rest.first().map(String::as_str).unwrap_or("");
            for (name, p) in index["packages"].as_object().unwrap() {
                if name.contains(query) {
                    println!(
                        "{name} {}  {}",
                        p["version"].as_str().unwrap_or(""),
                        p["source"].as_str().unwrap_or("")
                    );
                }
            }
            return Ok(());
        }
    }
    // Quem já está em dia só entra na contagem.
    let total = targets.len();
    targets.retain(|name| {
        read_meta(&db, name).and_then(|m| m["sha256"].as_str().map(str::to_owned))
            != index["packages"][name.as_str()]["sha256"].as_str().map(str::to_owned)
    });
    let ready = total - targets.len();
    if ready > 0 {
        println!("{GREEN}✓{OFF} {ready} já atualizado(s)");
    }
    if targets.is_empty() {
        println!("{GREEN}✓{OFF} Nada para fazer");
        return Ok(());
    }
    println!("{BOLD}Instalando {} pacote(s):{OFF} {DIM}{}{OFF}", targets.len(), targets.join(" "));
    let start = std::time::Instant::now();
    for (i, name) in targets.iter().enumerate() {
        print!("{DIM}[{}/{}]{OFF} ", i + 1, targets.len());
        install_one(&pfx, &db, &index, name)?;
    }
    println!(
        "{GREEN}{BOLD}✓ {} pacote(s) instalado(s) em {}s{OFF}",
        targets.len(),
        start.elapsed().as_secs()
    );
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("{RED}✗ kodaq:{OFF} {error}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use zip::write::SimpleFileOptions;

    fn make_pkg_zip(entries: &[(&str, &[u8], u32)]) -> Vec<u8> {
        let mut buf = Cursor::new(Vec::new());
        {
            let mut w = zip::ZipWriter::new(&mut buf);
            for (name, data, mode) in entries {
                let opts = SimpleFileOptions::default().unix_permissions(*mode);
                w.start_file(*name, opts).unwrap();
                w.write_all(data).unwrap();
            }
            w.finish().unwrap();
        }
        buf.into_inner()
    }

    #[test]
    fn order_and_traversal() {
        let v = json!({"packages":{"png":{"deps":["z"]},"z":{"deps":[]}}});
        let mut out = vec![];
        resolve(&v, "png", &mut BTreeSet::new(), &mut out).unwrap();
        assert_eq!(out, ["z", "png"]);
        assert!(resolve(&v, "../z", &mut BTreeSet::new(), &mut out).is_err());
    }

    #[test]
    fn forged_signature_rejected() {
        assert!(verify(b"{}", b"fake").is_err());
    }

    #[test]
    fn bad_hash_and_traversal_rejected() {
        let root = std::env::temp_dir().join(format!("kpm-test-sec-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let zip = make_pkg_zip(&[("bin/lua", b"elf", 0o755)]);
        assert!(stage_extract(&zip, &root.join("s1"), &"0".repeat(64)).is_err());

        let bad_zip = make_pkg_zip(&[("../evil", b"x", 0o644)]);
        let hash = sha256_hex(&bad_zip);
        assert!(stage_extract(&bad_zip, &root.join("s2"), &hash).is_err());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn install_uninstall_and_reverse_deps() {
        let root = std::env::temp_dir().join(format!("kpm-test-inst-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let pfx = root.join("usr");
        let db = db_dir(&pfx);
        fs::create_dir_all(&db).unwrap();

        let z_zip = make_pkg_zip(&[("lib/libz.a", b"z", 0o644)]);
        let z_hash = sha256_hex(&z_zip);
        let z_files = stage_extract(&z_zip, &db.join(".stage-z"), &z_hash).unwrap();
        deploy_staged(&pfx, &db, "zlib", &db.join(".stage-z"), &z_files, &json!({"version":"1.4","sha256":z_hash,"deps":[]})).unwrap();

        let app_zip = make_pkg_zip(&[("bin/lua", b"elf", 0o755), ("SYMLINKS.txt", b"lua\xe2\x86\x90./bin/lua5.4\n", 0o644)]);
        let app_hash = sha256_hex(&app_zip);
        let app_files = stage_extract(&app_zip, &db.join(".stage-lua"), &app_hash).unwrap();
        deploy_staged(&pfx, &db, "lua", &db.join(".stage-lua"), &app_files, &json!({"version":"5.4","sha256":app_hash,"deps":["zlib"]})).unwrap();

        assert!(pfx.join("bin/lua").exists());
        assert_eq!(fs::read_link(pfx.join("bin/lua5.4")).unwrap(), Path::new("lua"));
        assert!(remove_one(&pfx, &db, "zlib", false).is_err());

        remove_one(&pfx, &db, "lua", false).unwrap();
        assert!(!pfx.join("bin/lua").exists());
        assert!(pfx.join("lib/libz.a").exists());

        remove_one(&pfx, &db, "zlib", false).unwrap();
        assert!(!pfx.join("lib/libz.a").exists());
        let _ = fs::remove_dir_all(&root);
    }
}
