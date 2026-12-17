"""The verb and path of Python web routes, with the prefixes of routers. Nothing is run."""

from pathlib import Path

from pipelens.importer.tour import list_starts
from tests.importer.helpers import write_project
from tests.importer.test_tour import map_of


def routes(tmp_path: Path, files: dict[str, str]) -> dict[str, tuple[list[str], str | None]]:
    """Function name -> (reasons, route) of every entry point."""
    starts = list_starts(*map_of(write_project(tmp_path / "shop", files)))
    return {s.function.rsplit(".", 1)[1]: (s.reasons, s.route) for s in starts if s.reasons}


def test_fastapi_verbs_prefix_and_constants(tmp_path):
    source = (
        "from fastapi import APIRouter, FastAPI\n\n"
        'ITEM = "/{item_id}"\n'
        'router = APIRouter(tags=["items"], prefix="/items")\napp = FastAPI()\n\n'
        '@router.get(ITEM)\ndef one(item_id): ...\n\n'
        '@router.post("", status_code=201)\nasync def add(): ...\n\n'
        '@app.websocket("/live")\nasync def live(ws): ...\n\n'
        '@app.api_route(path="/any", methods=["GET", "POST"])\ndef both(): ...\n\n'
        "@app.get(make_path())\ndef unknown(): ...\n"
    )
    assert routes(tmp_path, {"api.py": source}) == {
        "one": (["web route GET /items/{item_id}"], "GET /items/{item_id}"),
        "add": (["web route POST /items"], "POST /items"),
        "live": (["web route WEBSOCKET /live"], "WEBSOCKET /live"),
        "both": (["web route GET /any", "web route POST /any"], "GET /any"),
        "unknown": (["web route"], None),
    }


def test_flask_blueprints(tmp_path):
    files = {
        "views.py": (
            'from flask import Blueprint\n\nbp = Blueprint("shop", __name__, url_prefix="/shop")\n'
            'admin = Blueprint("admin", __name__, url_prefix="/admin")\n\n'
            '@bp.route("/")\ndef index(): ...\n\n'
            '@admin.route("/users", methods=["POST"])\ndef add_user(): ...\n'
        ),
        "app.py": (
            "from flask import Flask\nfrom views import admin, bp\n\napp = Flask(__name__)\n"
            'app.register_blueprint(bp)\napp.register_blueprint(admin, url_prefix="/v2/admin")\n'
        ),
    }
    found = routes(tmp_path, files)
    assert found["index"][1] == "GET /shop/"
    assert found["add_user"][1] == "POST /v2/admin/users"  # the prefix given on registering wins


def test_include_router_from_other_files(tmp_path):
    files = {
        "shop/__init__.py": "",
        "shop/users.py": (
            'from fastapi import APIRouter\n\nrouter = APIRouter(prefix="/users")\n\n'
            '@router.get("/{name}")\ndef user(name): ...\n'
        ),
        "shop/v1.py": (
            "from fastapi import APIRouter\n\nfrom shop import users\n\n"
            'v1 = APIRouter()\nv1.include_router(users.router, prefix="/v1")\n'
        ),
        "shop/main.py": (
            "from fastapi import FastAPI\n\nfrom shop.v1 import v1\n\n\ndef create_app():\n"
            '    app = FastAPI()\n    app.include_router(v1, prefix="/api")\n    return app\n'
        ),
    }
    assert routes(tmp_path, files)["user"][1] == "GET /api/v1/users/{name}"


def test_a_prefix_we_cannot_read_gives_no_path_and_two_ways_give_the_routers_own(tmp_path):
    router = 'from fastapi import APIRouter, FastAPI\n\nrouter = APIRouter(prefix={})\napp = FastAPI()\n\n@router.get("/x")\ndef x(): ...\n'
    unreadable = routes(tmp_path / "a", {"api.py": router.format("settings.prefix")})
    assert unreadable["x"] == (["web route"], None)
    twice = router.format('"/r"') + 'app.include_router(router, prefix="/v1")\napp.include_router(router, prefix="/v2")\n'
    assert routes(tmp_path / "b", {"api.py": twice})["x"][1] == "GET /r/x"
