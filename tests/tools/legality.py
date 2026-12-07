"""Which moves a Pokémon can legitimately know at a given level."""


def build_parents(pokemon):
    parents = {name: set() for name in pokemon}
    for name, mon in pokemon.items():
        for evo in mon["evolutions"]:
            if evo["into"] in parents:
                parents[evo["into"]].add(name)
    return parents


def family_chain(name, parents):
    """The species plus every species it can evolve from."""
    seen, todo = set(), [name]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        todo.extend(parents.get(n, ()))
    return seen


def learnable_moves(data, name, level, parents=None):
    """Moves `name` can know at `level`: level-up moves (its own or a
    pre-evolution's) up to that level, TM/HM/tutor moves, and egg moves."""
    pokemon = data["pokemon"]
    if parents is None:
        parents = build_parents(pokemon)
    moves = set()
    for member in family_chain(name, parents):
        mon = pokemon[member]
        moves.update(m for lvl, m in mon["learnset"] if lvl <= level)
        moves.update(mon["tmhm"])
        moves.update(mon["egg_moves"])
    if name == "SMEARGLE" and level >= 1:
        moves.update(data["move_list"])  # Sketch can copy any move
        moves.discard("STRUGGLE")
    return moves


def default_moves(learnset, level):
    """The moves the game fills in for a Pokémon without a set moveset:
    level-up moves up to `level`, in order, skipping ones it already knows,
    and pushing the oldest out once it knows four (FillMoves)."""
    known = []
    for lvl, move in learnset:
        if lvl > level:
            break
        if move in known:
            continue
        if len(known) == 4:
            known.pop(0)
        known.append(move)
    return known
