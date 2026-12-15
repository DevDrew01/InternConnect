"""Optional grammar pass on resume lines by a self-hosted instruction-tuned model (thesis Chapter 3, PLAN.md D1).

Off unless IC_RESUME_MODEL=1. The model runs on this server from local files; no report text leaves it. Its answer is
only a suggestion: the app service uses a line only when it keeps the same words in the same order as the rule-drafted
line (app-service/resume_warnings.same_words), and a coordinator still approves every bullet.
"""
from functools import lru_cache
import os
from pathlib import Path
import threading

MODEL_NAME = 'qwen2.5-1.5b'
MODEL_REPO = 'Qwen/Qwen2.5-1.5B-Instruct'
MODEL_PATH = Path(__file__).resolve().parent / 'models' / 'Qwen2.5-1.5B-Instruct'
MAX_NEW_TOKENS = 120
SYSTEM = ('Turn the sentence into a resume bullet. Keep every task, every detail and the same meaning. Only remove the words I or we '
          'and fix the grammar. Never add a word such as Assisted, and never remove one. Answer with the bullet only.')
EXAMPLES = (('I assisted in filing the folders of the clinic.', 'Assisted in filing the folders of the clinic.'),
            ('We cleaned the laboratory computers and labeled each cable.', 'As part of a team, cleaned the laboratory computers and labeled each cable.'),
            ('I typed the minutes of the meeting and sent them to the staff.', 'Typed the minutes of the meeting and sent them to the staff.'))
_one_at_a_time = threading.Lock()   # one generation already uses the processor; more would slow all of them and use more memory


def enabled():
    return os.getenv('IC_RESUME_MODEL', '').strip() == '1'


@lru_cache(maxsize=1)
def load():
    if not (MODEL_PATH / 'model.safetensors').is_file():
        raise RuntimeError(f'Resume model files are missing from {MODEL_PATH}. Run `python download_model.py --resume-model` once.')
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(str(MODEL_PATH), local_files_only=True)
    # float32: on the development PC bfloat16 halved the memory (3.6 GB against 6.7 GB) but took about twice as long per line.
    model, info = AutoModelForCausalLM.from_pretrained(str(MODEL_PATH), local_files_only=True, dtype=torch.float32, output_loading_info=True)
    if info['missing_keys']:   # missing weights would be filled with random numbers
        raise RuntimeError('The resume model did not load completely. Download it again and restart the service.')
    return tokenizer, model.eval()


def generate(sentence):
    """The model's answer for one sentence of a report."""
    import torch
    tokenizer, model = load()
    messages = [{'role': 'system', 'content': SYSTEM}]
    for question, answer in EXAMPLES:
        messages += [{'role': 'user', 'content': question}, {'role': 'assistant', 'content': answer}]
    messages.append({'role': 'user', 'content': sentence})
    inputs = tokenizer.apply_chat_template(messages, add_generation_prompt=True, return_tensors='pt', return_dict=True)
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, temperature=None, top_p=None, top_k=None,
                                pad_token_id=tokenizer.eos_token_id)
    return tokenizer.decode(output[0, inputs['input_ids'].shape[1]:], skip_special_tokens=True)


def reword(sentences):
    """One line per sentence; '' where the answer is not a single line."""
    lines = []
    for sentence in sentences:
        with _one_at_a_time:
            answer = generate(' '.join(sentence.split())).strip()
        lines.append('' if '\n' in answer else answer.strip('"\' '))
    return lines
