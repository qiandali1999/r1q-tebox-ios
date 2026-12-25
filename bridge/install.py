"""Validate the app entry point and leave clipboard consent to iOS."""
import plistlib
import runpy
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as package:
    bundles = {
        path.split("/")[1] for path in package.namelist()
        if path.startswith("Payload/") and path.split("/")[1].endswith(".app")
    }
    if len(bundles) != 1:
        sys.exit("IPA 需要一个主应用")
    prefix = "Payload/" + bundles.pop() + "/"
    info = package.getinfo(prefix + "Info.plist")
    if info.file_size > 4 * 1024 * 1024:
        sys.exit("Info.plist 过大")
    metadata = plistlib.loads(package.read(info))
    executable = metadata.get("CFBundleExecutable")
    if not isinstance(executable, str) or not executable or "/" in executable or executable in (".", ".."):
        sys.exit("应用入口无效")
    if not metadata.get("CFBundleIdentifier") or prefix + executable not in package.namelist():
        sys.exit("缺少应用标识或可执行文件")

# The pinned vendor script normally writes a clipboard grant after submission.
# Disable only that optional post-install step for this process.
install = runpy.run_path("/usr/local/bin/idroid-install-ipa")["main"]
if "grant_pasteboard_tcc" not in install.__globals__:
    sys.exit("请核对安装器版本")
install.__globals__["grant_pasteboard_tcc"] = lambda bundle_id: None
install()
