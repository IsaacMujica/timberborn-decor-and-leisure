#!/usr/bin/env python3
"""Makes and checks a mod's own toolbar group. Building blueprints keep the game's ToolGroupId.

make:  toolbar_group.py make <package folder> --id AttachedStorage --order 21 --name-key AttachedStorage.ToolGroup
         --icon Sprites/AttachedStorage/ToolGroup --list src/ToolbarGroup.txt
       Writes the building list (embed it in the DLL) and the BlockObjectToolGroup blueprint.
check: toolbar_group.py check <package folder> --list src/ToolbarGroup.txt
       Fails when a building is missing from the list, a listed one doesn't exist, or a ToolbarSubgroup names a wrong
       building or group. Run it on the finished package.
"""
import argparse, json, pathlib, sys

STOCK = ['Paths', 'Landscaping', 'Storage', 'DistrictManagement', 'Housing', 'Water', 'Food', 'Wood', 'Metal', 'Power',
         'Science', 'Automation', 'Wellbeing', 'Decoration', 'Monuments', 'Ruins']

BETTER_TOOLBAR = 'LocalAI.TimberbornBetterToolbar'


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def buildings(root):
    """Name -> (stock group, order) of every building with a place in the toolbar."""
    found = {}
    for path in root.rglob('*.blueprint.json'):
        spec = load(path).get('PlaceableBlockObjectSpec') or {}
        if spec.get('ToolGroupId') and not spec.get('DevModeTool'):
            found[path.name[:-len('.blueprint.json')]] = (spec['ToolGroupId'], spec.get('ToolOrder', 0))
    return found


def rank(item):
    name, (group, order) = item
    return STOCK.index(group) if group in STOCK else len(STOCK), order, name


def make(args, root):
    if not (root / 'manifest.json').is_file():
        sys.exit(f'{root} is not a mod folder: no manifest.json')
    found = buildings(root)
    if not found:
        sys.exit('no buildings found')
    unknown = sorted({g for g, _ in found.values()} - set(STOCK))
    if unknown:
        sys.exit(f'buildings must keep a group of the game, not {unknown}')
    names = [name for name, _ in sorted(found.items(), key=rank)]
    args.list.write_text(f'[{args.id}]' + (f' {args.first}' if args.first else '') + '\n' + '\n'.join(names) + '\n', encoding='utf-8')
    base = root / 'Blueprints' if (root / 'Blueprints').is_dir() else root
    target = base / 'BlockObjectToolGroups' / f'BlockObjectToolGroup.{args.id}.blueprint.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({'BlockObjectToolGroupSpec': {
        'Id': args.id, 'Order': args.order, 'NameLocKey': args.name_key, 'Icon': args.icon, 'FallbackGroup': False}},
        indent=2) + '\n', encoding='utf-8')
    print(f'{len(names)} buildings in {args.id}; wrote {args.list} and {target}')


def check(args, root):
    found, errors = buildings(root), []
    lines = [line.strip() for line in args.list.read_text(encoding='utf-8').splitlines() if line.strip()]
    groups = [line[1:line.index(']')] for line in lines if line.startswith('[')]
    listed = [line for line in lines if not line.startswith('[')]
    errors += [f'not in the list: {n}' for n in sorted(set(found) - set(listed))]
    errors += [f'listed but not in the package: {n}' for n in sorted(set(listed) - set(found))]
    errors += [f'{n} has group {g}, not a group of the game' for n, (g, _) in found.items() if g not in STOCK]
    optional = [m['Id'] for m in load(root / 'manifest.json').get('OptionalMods', [])]
    if BETTER_TOOLBAR not in optional:
        errors.append(f'manifest.json: {BETTER_TOOLBAR} is not in OptionalMods')
    made = {}
    for path in root.rglob('BlockObjectToolGroup.*.blueprint.json'):
        spec = load(path)['BlockObjectToolGroupSpec']
        made[spec['Id']] = spec
    texts = ''.join(p.read_text(encoding='utf-8-sig') for p in root.rglob('*.csv'))
    for group in groups:
        if group not in made:
            errors.append(f'no BlockObjectToolGroup blueprint for {group}')
            continue
        if not list(root.rglob(made[group]['Icon'].split('/')[-1] + '.png')):
            errors.append(f'{group}: icon {made[group]["Icon"]} is not in the package')
        if made[group]['NameLocKey'] not in texts:
            errors.append(f'{group}: no text for {made[group]["NameLocKey"]}')
    for path in root.rglob('ToolbarSubgroup.*.blueprint.json'):
        spec = load(path)['ToolbarSubgroupSpec']
        for name in spec['Buildings']:
            if name not in found:
                errors.append(f'{path.name}: no building {name}')
            elif spec['ToolGroupId'] != 'BlockObjectToolGroupSpec.' + found[name][0]:
                errors.append(f'{path.name}: {name} is in {found[name][0]}')
        if not spec['TitleLocKey'].startswith('BetterToolbar.') and spec['TitleLocKey'] not in texts:
            errors.append(f'{path.name}: no text for {spec["TitleLocKey"]}')
    print('\n'.join('FAIL ' + e for e in errors) or f'OK: {len(found)} buildings')
    sys.exit(bool(errors))


parser = argparse.ArgumentParser()
parser.add_argument('action', choices=('make', 'check'))
parser.add_argument('package', type=pathlib.Path)
parser.add_argument('--list', type=pathlib.Path, required=True)
parser.add_argument('--id')
parser.add_argument('--order', type=int)
parser.add_argument('--first', type=int, help='toolbar order of the first building, for an add-on in another mod\'s group')
parser.add_argument('--name-key')
parser.add_argument('--icon')
arguments = parser.parse_args()
if arguments.action == 'make' and None in (arguments.id, arguments.order, arguments.name_key, arguments.icon):
    parser.error('make needs --id, --order, --name-key and --icon')
(make if arguments.action == 'make' else check)(arguments, arguments.package)
