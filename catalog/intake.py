from catalog.roles import require_registered_roles
from catalog.scenes import build_source_scenes, fields, identifier
from catalog.store import Problem, get_import, json_text, save_import, transaction


def import_script(db, request):
    fields(request, ('script', 'scenes'))
    script = identifier(request['script'])
    scenes = build_source_scenes(request['scenes'])
    parameters = json_text(request)
    with transaction(db):
        previous = get_import(db, script)
        if previous is not None:
            if previous != parameters:
                raise Problem(409, 'import_conflict', 'script already has a different import')
        else:
            require_registered_roles(db, (line.role for scene in scenes for line in scene.lines))
            save_import(db, script, parameters, scenes)
    return {'script': script, 'scenes': [scene.scene for scene in scenes]}
