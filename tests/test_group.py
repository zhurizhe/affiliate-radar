from tests.test_cli import CLI, ROOT
from tests.fixtures import variants, write
from tests.test_query import ids


def members(result):
    return {g["key"]: ids({"rows": g["members"]}) for g in result["groups"]}


class Groups(CLI):
    def test_groups(self):
        reverse = self.work / "reverse.json"
        write(reverse, dict(variants())["reverse"])
        answers = []
        for name, path in (("one", ROOT / "examples/demo.json"), ("two", reverse)):
            self.call("--db", name, "import", path)
            def ask(*args):
                return self.call("--db", name, "group", "--by", *args)
            tags = ask("tag")
            answers.append(tags)
            self.assertEqual(tags["total"], 5)
            self.assertEqual(members(tags), dict(backup=list("ABE"), storage=list("AC")))
            self.assertEqual(tags["unassigned"][0]["id"], "demo:D")
            self.assertEqual(tags["unassigned"][0]["reason"], "UNKNOWN")
            self.assertEqual(tags["demand"], "UNKNOWN")
            self.assertEqual(members(ask("category", "--market", "US", "--category", "backup")),
                             dict(backup=list("ABDE")))
            self.assertEqual(members(ask("category", "--market", "FR", "--category", "backup")),
                             dict(backup=[]))
            self.assertEqual(members(ask("tag", "--key", "absent")), dict(absent=[]))
        self.assertEqual(*answers)
