from pipeline.steps import features, train


def main() -> None:
    frame = features.build("export.csv", seed=7)
    train.fit(frame, seed=7)


if __name__ == "__main__":
    main()
