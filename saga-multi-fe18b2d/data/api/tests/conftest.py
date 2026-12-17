import os

# Avant l'import de l'application, qui refuse de démarrer sans clé.
os.environ["AQUASAVE_JWT_SECRET"] = "s" * 32
