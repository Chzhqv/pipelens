"""Arguments and results that previews may show, and an exception whose message must not be kept."""

from work import Loud


def greet(name, token, thing):
    return "hello " + name


def fail():
    raise KeyError("the secret message 4711")


def values_main():
    greet("Ada " + "x" * 200, "sk-" + "abcdefghijklmnop1234567890", Loud())
    try:
        fail()
    except KeyError:
        pass


if __name__ == "__main__":
    values_main()
