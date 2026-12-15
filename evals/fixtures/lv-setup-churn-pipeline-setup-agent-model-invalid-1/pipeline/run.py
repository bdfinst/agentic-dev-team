import joblib

from pipeline import config
from pipeline.steps import features, train


def main() -> None:
    settings = config.load()
    frame = features.build(settings["export_path"], seed=settings["seed"])
    joblib.dump(train.fit(frame, seed=settings["seed"]), "model.joblib")


if __name__ == "__main__":
    main()
