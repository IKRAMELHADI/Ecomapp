import os

# Avant l'import de l'application, qui refuse de démarrer sans clé.
os.environ["JWT_SECRET"] = "s" * 32
