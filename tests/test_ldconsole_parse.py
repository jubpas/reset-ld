from reset_ld.ldconsole import parse_list2, LDConsole, CommandResult


SAMPLE = (
    "0,LDPlayer,658490,984644,1,35256,28732,1920,1080,280\n"
    "1,Base-TS,0,0,0,-1,-1,1280,720,240\n"
    "2,Base-TS-2,1576412,9634500,1,42184,41532,1280,720,240\n"
)


def test_parse_list2_counts_and_fields():
    instances = parse_list2(SAMPLE)
    assert len(instances) == 3
    assert instances[0].index == 0
    assert instances[0].name == "LDPlayer"
    assert instances[0].running is True
    assert instances[1].running is False


def test_parse_list2_ignores_blank_lines():
    assert parse_list2("\n\n" + SAMPLE + "\n") == parse_list2(SAMPLE)


def test_parse_list2_skips_malformed_rows():
    assert parse_list2("garbage\n0,LDPlayer,1,2,1,3,4,5,6,7\n") == \
        [__import__("reset_ld.ldconsole", fromlist=["Instance"]).Instance(0, "LDPlayer", True)]


def test_ldconsole_builds_expected_argv():
    calls = []

    def fake_runner(argv):
        calls.append(argv)
        return CommandResult(0, "", "")

    ld = LDConsole(r"D:\LDPlayer\LDPlayer9\ldconsole.exe", runner=fake_runner)
    ld.quit(2)
    ld.launch(2)
    ld.adb(2, "shell pm clear com.x")
    ld.getprop(2, "sys.boot_completed")
    ld.modify(["--index", "2", "--imei", "auto"])

    assert calls[0] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "quit", "--index", "2"]
    assert calls[1] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "launch", "--index", "2"]
    assert calls[2] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "adb", "--index", "2",
                        "--command", "shell pm clear com.x"]
    assert calls[3] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "getprop", "--index", "2",
                        "--key", "sys.boot_completed"]
    assert calls[4] == [r"D:\LDPlayer\LDPlayer9\ldconsole.exe", "modify", "--index", "2",
                        "--imei", "auto"]


def test_command_result_ok():
    assert CommandResult(0, "", "").ok is True
    assert CommandResult(1, "", "err").ok is False
