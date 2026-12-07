fn main() {
    // gpui-component enables gpui-fast's windows-manifest-provided-by-host feature.
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        println!("cargo:rerun-if-changed=windows.rc");
        println!("cargo:rerun-if-changed=windows.manifest.xml");
        embed_resource::compile("windows.rc", embed_resource::NONE)
            .manifest_required()
            .expect("embed GPUI's Windows manifest");
    }
}
