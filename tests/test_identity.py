import random
from reset_ld import identity


def test_random_device_returns_known_pair():
    dev = identity.random_device(random.Random(0))
    assert dev in identity.DEVICES
    manufacturer, model = dev
    assert manufacturer and model


def test_random_phone_number_format():
    for seed in range(20):
        num = identity.random_phone_number(random.Random(seed))
        assert len(num) == 10
        assert num.isdigit()
        assert num.startswith("0")


def test_random_device_is_deterministic_with_seed():
    assert identity.random_device(random.Random(5)) == identity.random_device(random.Random(5))
