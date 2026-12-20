"""Re-run the notebook in THIS Python environment so artefacts match the installed scikit-learn.
Needs: pip install nbformat nbconvert ipykernel   (then: python rebuild_artifacts.py)"""
import subprocess, sys
from pathlib import Path
nb = Path(__file__).resolve().parent.parent / "notebooks" / "CampusAccompany_AI.ipynb"
subprocess.check_call([sys.executable, "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute", "--inplace",
                       "--ExecutePreprocessor.timeout=1800", str(nb)])
print("Artefacts rebuilt. Now run: python app.py")
