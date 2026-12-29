from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.protocol import ptypes


class PtypesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = ptypes.load_schema()

    def test_schema_meta(self) -> None:
        meta = ptypes.schema_meta()
        self.assertEqual(meta["message_count"], 5055)
        self.assertEqual(meta["enum_count"], 334)
        self.assertEqual(meta["field_count"], 14995)
        self.assertEqual(meta["cmd_message_count"], 2706)
        self.assertEqual(ptypes.get_cmd_id("PlayerGetTokenCsReq"), 8882)

    def test_simple_roundtrip(self) -> None:
        msg = ptypes.make("ConfigShowTip", tip_id=123)
        raw = msg.encode()
        self.assertEqual(raw.hex(), "087b")
        self.assertEqual(ptypes.decode("ConfigShowTip", raw).tip_id, 123)
        self.assertEqual(ptypes.decode("ConfigShowTip", b"").tip_id, 0)

    def test_xor_field(self) -> None:
        raw = ptypes.make("DummyScRsp", retcode=7).encode()
        # field 9 varint: (7 ^ 13572) = 13571 -> 83 6a
        self.assertEqual(raw.hex(), "48836a")
        self.assertEqual(ptypes.decode("DummyScRsp", raw).retcode, 7)
        # signed roundtrip
        for value in (-1, -5, 1, 1822):
            raw = ptypes.make("DummyScRsp", retcode=value).encode()
            self.assertEqual(ptypes.decode("DummyScRsp", raw).retcode, value)

    def test_bytes_and_str_input(self) -> None:
        msg = ptypes.make("ActionOpenUi", ui="abc", store_template_id=1141)
        raw = msg.encode()
        self.assertEqual(raw.hex(), "0a0361626320f508")
        dec = ptypes.decode("ActionOpenUi", raw)
        self.assertEqual(dec.ui, b"abc")
        self.assertEqual(dec.store_template_id, 1141)
        self.assertEqual(dec.args, 0)
        self.assertEqual(dec.npc_id, 0)
        self.assertEqual(dec.to_dict()["ui"], b"abc")
        self.assertEqual(ptypes.make("ActionOpenUi", ui=b"xyz").encode().hex(), "0a0378797a")

    def test_repeated_key_value(self) -> None:
        msg = ptypes.make("POCANDPLJKH")
        msg.set_field(
            "KFNFFMHPNLE",
            [ptypes.KeyValue(5, True), ptypes.KeyValue(7, False)],
        )
        raw = msg.encode()
        self.assertEqual(raw.hex(), "6a04080510016a020807")
        dec = ptypes.decode("POCANDPLJKH", raw)
        self.assertEqual(
            dec.KFNFFMHPNLE,
            [ptypes.KeyValue(5, True), ptypes.KeyValue(7, False)],
        )
        # 第二个 value=False 为默认值，不写入 entry
        self.assertEqual(dec.KFNFFMHPNLE[1].value, False)

    def test_repeated_key_value_message_value(self) -> None:
        found = None
        for name, message in self.schema["messages"].items():
            for field in message["fields"]:
                t = field["type"]
                if (
                    t["kind"] == "key_value"
                    and t["value"]["kind"] == "message"
                    and field["repeated"]
                ):
                    found = (name, field)
                    break
            if found:
                break
        if not found:
            self.skipTest("no KeyValue with message value in schema")
        name, field = found
        value_type = field["type"]["value"]["name"]
        key_type = field["type"]["key"]
        if key_type["kind"] == "int":
            key_value = 3
        elif key_type["kind"] == "bytes":
            key_value = b"k"
        elif key_type["kind"] == "bool":
            key_value = True
        elif key_type["kind"] == "enum":
            key_value = next(iter(ptypes.get_enum_values(key_type["name"]).values()))
        else:
            self.skipTest(f"unsupported key type in test: {key_type}")
        nested = ptypes.make(value_type)
        msg = ptypes.make(name)
        msg.set_field(field["name"], [ptypes.KeyValue(key_value, nested)])
        raw = msg.encode()
        dec = ptypes.decode(name, raw)
        entries = dec.get_field(field["name"])
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].key, key_value)
        self.assertIsInstance(entries[0].value, ptypes.Message)
        self.assertEqual(entries[0].value.type_name, value_type)

    def test_oneof(self) -> None:
        msg = ptypes.make("SceneEntityInfo")
        avatar = ptypes.make("SceneAvatarInfo")
        msg.set_oneof("entity", "Avatar", avatar)
        raw = msg.encode()
        dec = ptypes.decode("SceneEntityInfo", raw)
        variant, value = dec.get_oneof("entity")
        self.assertEqual(variant, "Avatar")
        self.assertEqual(value.type_name, "SceneAvatarInfo")
        self.assertIsNone(dec.Monster)
        # 设置另一个 variant 会清掉旧的
        msg.set_oneof("entity", "Monster", ptypes.make("SceneMonsterInfo"))
        self.assertIsNone(msg.Avatar)
        dec2 = ptypes.decode("SceneEntityInfo", msg.encode())
        self.assertEqual(dec2.get_oneof("entity")[0], "Monster")

    def test_optional_enum(self) -> None:
        found = None
        for name, message in self.schema["messages"].items():
            for field in message["fields"]:
                if (
                    field["type"]["kind"] == "enum"
                    and field["optional"]
                    and field["oneof"] is None
                ):
                    found = (name, field)
                    break
            if found:
                break
        self.assertIsNotNone(found)
        name, field = found
        enum_values = ptypes.get_enum_values(field["type"]["name"])
        value = next(iter(enum_values.values()))
        msg = ptypes.make(name)
        self.assertIsNone(msg.get_field(field["name"]))
        msg.set_field(field["name"], value)
        raw = msg.encode()
        self.assertGreater(len(raw), 0)
        dec = ptypes.decode(name, raw)
        self.assertEqual(dec.get_field(field["name"]), value)
        # 未知枚举值解码回落 0
        msg.set_field(field["name"], 123456789)
        dec2 = ptypes.decode(name, msg.encode())
        self.assertEqual(dec2.get_field(field["name"]), 0)

    def test_repeated_int_packed_decode(self) -> None:
        found = None
        for name, message in self.schema["messages"].items():
            for field in message["fields"]:
                if (
                    field["repeated"]
                    and field["type"]["kind"] == "int"
                    and not field["type"]["signed"]
                    and field["type"]["bits"] == 32
                ):
                    found = (name, field)
                    break
            if found:
                break
        self.assertIsNotNone(found)
        name, field = found
        tag = (field["number"] << 3) | 2  # length-delimited (packed)
        payload = bytes([1, 2, 3])
        raw = ptypes._encode_varint(tag) + ptypes._encode_varint(len(payload)) + payload
        dec = ptypes.decode(name, raw)
        self.assertEqual(dec.get_field(field["name"]), [1, 2, 3])
        # 编码侧保持非 packed（逐元素带 tag）
        msg = ptypes.make(name)
        msg.set_field(field["name"], [1, 2])
        encoded = msg.encode()
        self.assertEqual(
            encoded,
            ptypes._encode_varint((field["number"] << 3) | 0) + b"\x01"
            + ptypes._encode_varint((field["number"] << 3) | 0) + b"\x02",
        )

    def test_unknown_field_skipped(self) -> None:
        base = ptypes.make("ConfigShowTip", tip_id=123).encode()
        unknown = ptypes._encode_varint((99 << 3) | 0) + ptypes._encode_varint(5)
        unknown_len = ptypes._encode_varint((98 << 3) | 2) + ptypes._encode_varint(3) + b"xyz"
        dec = ptypes.decode("ConfigShowTip", base + unknown + unknown_len)
        self.assertEqual(dec.tip_id, 123)

    def test_attribute_protection(self) -> None:
        msg = ptypes.make("ConfigShowTip")
        with self.assertRaises(AttributeError):
            msg.no_such_field = 1
        with self.assertRaises(AttributeError):
            _ = msg.no_such_field


if __name__ == "__main__":
    unittest.main()
