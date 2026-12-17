"""Generate a local account password verifier without writing the password."""

from getpass import getpass

from services.security import password_verifier


if __name__ == "__main__":
    password = getpass("Mot de passe AquaSave : ")
    confirm = getpass("Confirmation : ")
    if not 12 <= len(password) <= 256 or password != confirm:
        raise SystemExit("Le mot de passe doit être confirmé et contenir de 12 à 256 caractères.")
    print(password_verifier(password))
