import joblib

from pipeline.steps import features, train


def main() -> None:
    frame = features.build("export.csv", seed=7)
    joblib.dump(train.fit(frame, seed=7), "model.joblib")


if __name__ == "__main__":
    main()
