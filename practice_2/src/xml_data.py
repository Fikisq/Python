"""Преобразование XML с сохранением чисел, списков и пустых значений."""

from xml.etree import ElementTree as ET


def make_element(name: str, value) -> ET.Element:
    node = ET.Element(name)
    if value is None:
        node.set("type", "null")
    elif isinstance(value, dict):
        node.set("type", "dict")
        for key, item in value.items():
            node.append(make_element(key, item))
    elif isinstance(value, list):
        node.set("type", "list")
        for item in value:
            node.append(make_element("item", item))
    elif isinstance(value, bool):
        node.set("type", "bool")
        node.text = str(value).lower()
    elif isinstance(value, int):
        node.set("type", "int")
        node.text = str(value)
    else:
        node.text = str(value)
    return node


def read_element(node: ET.Element):
    kind = node.get("type")
    if kind == "null":
        return None
    if kind == "list":
        return [read_element(child) for child in node]
    if kind == "dict" or len(node):
        return {child.tag: read_element(child) for child in node}
    if kind == "int":
        return int(node.text)
    if kind == "bool":
        return node.text == "true"
    return node.text or ""


def encode(value, root: str = "response") -> bytes:
    return ET.tostring(
        make_element(root, value), encoding="utf-8", xml_declaration=True,
    )


def decode(data: bytes):
    return read_element(ET.fromstring(data))
