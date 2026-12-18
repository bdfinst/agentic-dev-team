import joblib
import pandas as pd
from sklearn.metrics import accuracy_score

from pipeline import config
from pipeline.steps import features


def score_accuracy(model, frame: pd.DataFrame) -> float:
    return accuracy_score(frame["churned"], model.predict(frame.drop(columns="churned")))


def main() -> None:
    frame = features.build("holdout.csv", seed=config.load()["seed"])
    print(f"accuracy: {score_accuracy(joblib.load('model.joblib'), frame):.3f}")


if __name__ == "__main__":
    main()
