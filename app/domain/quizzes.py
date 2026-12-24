def indices(value):
    return [value] if isinstance(value, int) else value


def valid(value, options):
    selected = indices(value)
    return len(set(selected)) == len(selected) and all(0 <= i < len(options) for i in selected)


def grade(questions, answers, finish):
    if len(answers) != len(questions):
        raise ValueError("Invalid quiz answers")
    score = 0
    for answer, question in zip(answers, questions, strict=True):
        if answer is None and not finish:
            continue
        if answer is None or not valid(answer, question["options"]):
            raise ValueError("Invalid quiz answers")
        expected = set(indices(question["correct"]))
        selected = set(indices(answer))
        if len(expected) == 1 and len(selected) > 1:
            raise ValueError("Invalid quiz answers")
        score += selected == expected
    return score if finish else None
