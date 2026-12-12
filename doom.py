original_install = base["install_guardian"]

def upgraded_install(engine, legacy):
    engine = original_install(engine, legacy)
    install(engine, base)
    return engine

base["install_guardian"] = upgraded_install
