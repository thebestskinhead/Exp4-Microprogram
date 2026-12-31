"""Write an assembled program into a copy of the experiment's native circuit."""

import re
import shutil
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, unescape

import ms14_codec


def stored_path(path):
    value = str(path.resolve())
    if value.isascii():
        return "&ASC" + value
    encoded = "".join(
        chr(codepoint) if codepoint < 128 else f"_uc1{codepoint:04x}"
        for codepoint in (int.from_bytes(chunk, "little") for chunk in utf16_units(value))
    )
    return "&UNI" + encoded


def utf16_units(value):
    encoded = value.encode("utf-16-le")
    return (encoded[i:i+2] for i in range(0, len(encoded), 2))


def xml_attribute(value):
    return escape(value, {'"': "&quot;"})


def update_instrument(xml, words):
    instrument = re.search(
        r'<CSourceSymbolCollectNode\b[^>]*\bCompLongName="&amp;ASCXWG1#[^"]*"[^>]*>'
        r'.*?</CSourceSymbolCollectNode>', xml, re.S,
    )
    if instrument is None:
        raise ValueError("电路中找不到 XWG1 字发生器")
    node = ET.fromstring(instrument[0])
    fields = {e.attrib["Key"].removeprefix("&ASCNI_EWB_"): e[0] for e in node.iter("Element")}
    try:
        settings = {
            "WGENMODE": 1,
            "INITIALADDRESS": 0,
            "CURRENTADDRESS": 0,
            "EDITADDRESS": 0,
            "FINALADDRESS": len(words)-1,
            "MAXBUFFERSIZE": len(words),
        }
        for name, value in settings.items():
            fields[name].set("Data", str(value))
        for name, values in (("WGENVALUES", words), ("WGENBPS", [0] * len(words))):
            elements = fields[name].find("Elements")
            template = elements[0]
            elements.clear()
            for value in values:
                ET.SubElement(elements, template.tag, {**template.attrib, "Data": str(value)})
    except (AttributeError, IndexError, KeyError) as exc:
        raise ValueError("XWG1 的存储布局与实验模板不兼容") from exc
    return xml[:instrument.start()] + ET.tostring(node, encoding="unicode") + xml[instrument.end():]


def program_project(template, project, words):
    template = template.resolve()
    project = project.resolve()
    if project.suffix.lower() != ".ms14" or project == template:
        raise ValueError("电路输出须为不同于模板的 .ms14 文件")
    if project.exists():
        raise ValueError(f"电路输出已存在，{project}")
    try:
        raw = ms14_codec.decode(template.read_bytes()).decode("ascii")
    except (UnicodeError, ValueError, IndexError) as exc:
        raise ValueError("无法解码实验模板") from exc
    for bit in range(8):
        if f"WG{19+bit:02}_IMM{bit}" not in raw:
            raise ValueError("模板缺少 26:19 位立即数的输入接线")
    raw = update_instrument(raw, words)

    block_folder = project.parent / "blocks"
    block_paths = {}

    def relocate(match):
        name = unescape(match[2]).rsplit("\\", 1)[-1]
        source = template.parent / "blocks" / name
        dest = block_folder / name
        if not source.is_file():
            raise ValueError(f"模板的 blocks 中缺少 {name}")
        block_paths[source] = dest
        return f'{match[1]}{xml_attribute(stored_path(dest))}"'

    raw = re.sub(r'(<CHierBlock\b[^>]*?\bFileName=")([^"]+)"', relocate, raw)
    if not block_paths:
        raise ValueError("电路中找不到层次块")

    def relocate_sheet(match):
        name = unescape(match[2]).rsplit("\\", 1)[-1]
        dest = block_paths.get(template.parent / "blocks" / name)
        if dest is None:
            return match[0]
        return f'{match[1]}{xml_attribute(stored_path(dest))}"'

    raw = re.sub(
        r'(<Group\b[^>]*\bClass="CSheetComponentMSM"[^>]*?\bPathAbs=")([^"]+)"', relocate_sheet, raw,
    )

    def relocate_reference(match):
        value = unescape(match[3])
        parts = value.split("!0")
        if len(parts) < 7 or not parts[4].lower().endswith(".ms14"):
            return match[0]
        parts[4] = stored_path(project)[4:]
        value = "!0".join(parts)
        return (f'{match[1]}RefDesStrSize="{len(value)-4}"{match[2]}'
                f'RefDes="{xml_attribute(value)}"')

    raw = re.sub(
        r'(<RefDesInfoData\b[^>]*?)RefDesStrSize="\d+"([^>]*?)RefDes="([^"]*)"',
        relocate_reference, raw,
    )
    data = ms14_codec.encode(raw.encode("ascii"))
    for source, dest in block_paths.items():
        if dest.exists() and dest.read_bytes() != source.read_bytes():
            raise ValueError(f"输出目录中已有不同版本的层次块，{dest}")
    block_folder.mkdir(parents=True, exist_ok=True)
    for source, dest in block_paths.items():
        if not dest.exists():
            shutil.copyfile(source, dest)
    with project.open("xb") as file:
        file.write(data)
