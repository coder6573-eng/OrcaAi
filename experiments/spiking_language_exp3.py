import numpy as np

rng = np.random.default_rng(42)

sentences = [
    "ram is a boy", "hari is a boy", "sita is a girl", "gita is a girl",
    "ram is playing football", "hari is playing volleyball",
    "sita is playing volleyball", "gita is playing guitar",
    "i am playing guitar", "i am a student", "you are a student",
    "they are playing football", "we are playing volleyball",
    "ram is a student", "hari is playing football", "i am a boy",
    "you are playing guitar", "they are a group"
]

vocab = sorted(set(" ".join(sentences).split()))
word_to_id = {w: i for i, w in enumerate(vocab)}
id_to_word = {i: w for w, i in word_to_id.items()}
V = len(vocab)

N = 100
INPUT_SIZE = 32

word_codes = rng.normal(size=(V, INPUT_SIZE))
word_codes /= np.linalg.norm(word_codes, axis=1, keepdims=True)

W_input = rng.normal(0, 0.5, (N, INPUT_SIZE))
W_recurrent = rng.normal(0, 0.15, (N, N))
mask = rng.random((N, N)) < 0.08
W_recurrent *= mask
np.fill_diagonal(W_recurrent, 0)

eigenvalues = np.linalg.eigvals(W_recurrent)
W_recurrent *= 0.8 / max(np.max(np.abs(eigenvalues)), 1e-8)

THRESHOLD = 1.0
LEAK = 0.85
REFRACTORY_DECAY = 0.65
trace_decay = 0.9

W_output = np.zeros((V, N))
LEARNING_RATE = 0.015

def process_word(word_id, state, voltage, trace):
    input_current = W_input @ word_codes[word_id]
    spike_activity = np.zeros(N)

    for _ in range(8):
        recurrent_current = W_recurrent @ state
        voltage = LEAK * voltage + input_current + recurrent_current
        spikes = (voltage >= THRESHOLD).astype(float)
        voltage -= spikes * THRESHOLD
        state = REFRACTORY_DECAY * state + spikes
        trace = trace_decay * trace + spikes
        spike_activity += spikes

    neural_state = 0.5 * state + 0.5 * trace
    return state, voltage, trace, neural_state

def train_network():
    for epoch in range(150):
        total_error = 0.0

        for sentence in sentences:
            state = np.zeros(N)
            voltage = np.zeros(N)
            trace = np.zeros(N)

            words = sentence.split()
            for current, target in zip(words[:-1], words[1:]):
                current_id = word_to_id[current]
                target_id = word_to_id[target]

                state, voltage, trace, activity = process_word(
                    current_id, state, voltage, trace
                )

                scores = W_output @ activity
                exp_scores = np.exp(scores - np.max(scores))
                probabilities = exp_scores / exp_scores.sum()

                error = -probabilities
                error[target_id] += 1.0
                W_output[:] += (
                    LEARNING_RATE * error[:, None] * activity[None, :]
                )
                total_error += -np.log(probabilities[target_id] + 1e-9)

        if epoch % 25 == 0:
            print(f"Epoch: {epoch} | Loss: {total_error:.3f}")

def evaluate():
    correct = 0
    total = 0

    for sentence in sentences:
        state = np.zeros(N)
        voltage = np.zeros(N)
        trace = np.zeros(N)
        words = sentence.split()

        for current, target in zip(words[:-1], words[1:]):
            state, voltage, trace, activity = process_word(
                word_to_id[current], state, voltage, trace
            )
            prediction = int(np.argmax(W_output @ activity))
            correct += int(id_to_word[prediction] == target)
            total += 1

    accuracy = 100.0 * correct / total if total else 0.0
    print(f"Training transition accuracy: {accuracy:.2f}% ({correct}/{total})")
    return accuracy

def generate(start_word, length=6):
    state = np.zeros(N)
    voltage = np.zeros(N)
    trace = np.zeros(N)
    current_id = word_to_id[start_word]
    result = [start_word]

    for _ in range(length):
        state, voltage, trace, activity = process_word(
            current_id, state, voltage, trace
        )
        scores = W_output @ activity
        scores[current_id] -= 0.2
        probabilities = np.exp(scores - np.max(scores))
        probabilities /= probabilities.sum()
        current_id = int(rng.choice(V, p=probabilities))
        result.append(id_to_word[current_id])

    return " ".join(result)

if __name__ == "__main__":
    print("EXPERIMENT 3: RECURRENT SPIKING LANGUAGE NETWORK")
    print(f"Vocabulary: {V} words | Neurons: {N} | Sentences: {len(sentences)}")
    print("Training...")
    train_network()
    print("\nEvaluation...")
    evaluate()
    print("\nGenerated samples:")
    for seed in ["ram", "hari", "sita", "i", "you", "we"]:
        print(f"{seed} -> {generate(seed)}")
    print("\nLimitations: supervised next-word readout; tiny training corpus;")
    print("training accuracy is not evidence of general language understanding.")
