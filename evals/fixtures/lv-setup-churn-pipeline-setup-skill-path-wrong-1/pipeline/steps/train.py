import pandas as pd
from sklearn.linear_model import LogisticRegression


def fit(frame: pd.DataFrame, seed: int) -> LogisticRegression:
    model = LogisticRegression(random_state=seed)
    model.fit(frame.drop(columns="churned"), frame["churned"])
    return model
