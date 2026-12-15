from pathlib import Path
import sys

from huggingface_hub import snapshot_download


MODEL_REPO = 'sentence-transformers/all-MiniLM-L6-v2'
MODEL_PATH = Path(__file__).resolve().parent / 'models' / 'all-MiniLM-L6-v2'


if __name__ == '__main__':
    snapshot_download(repo_id=MODEL_REPO, local_dir=MODEL_PATH)
    print(f'Model files saved to {MODEL_PATH}')
    if '--resume-model' in sys.argv[1:]:   # optional, about 3.1 GB (see resume_model.py)
        import resume_model
        snapshot_download(repo_id=resume_model.MODEL_REPO, local_dir=resume_model.MODEL_PATH,
                          allow_patterns=['*.json', 'model.safetensors', 'merges.txt', 'LICENSE'])
        print(f'Resume model files saved to {resume_model.MODEL_PATH}')
