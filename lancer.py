"""Point d'entrée de l'application installée (Anonymiseur.exe)."""
import sys


def main():
    if "--autotest" in sys.argv:
        from autotest import autotest
        sys.exit(autotest(sys.argv[sys.argv.index("--autotest") + 1:]))
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        sys.argv = [sys.argv[0]] + sys.argv[2:]
        import anonymiser
        anonymiser.main()
        return
    import echelle
    echelle.activer_haute_resolution()
    import interface
    interface.Application().lancer()


if __name__ == "__main__":
    main()
