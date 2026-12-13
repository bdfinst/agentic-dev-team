import pandas as pd


def build(path: str, seed: int) -> pd.DataFrame:
    frame = pd.read_csv(path)
    print(f"features: {len(frame)} rows in")
    frame = frame.sample(frac=1.0, random_state=seed)
    print(f"features: {len(frame)} rows out")
    return frame
