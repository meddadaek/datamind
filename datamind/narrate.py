"""Plain-language explanations. Every number on screen gets a sentence saying what it means."""
from __future__ import annotations

GRADE_TEXT = {
    "A": "This dataset is in good shape. Aggregates and models built on it should be trustworthy.",
    "B": "Usable, with a few defects worth fixing before you report numbers from it.",
    "C": "Fixable, but do not report from it as-is — several columns will distort aggregates.",
    "D": "Substantially damaged. Analysis on this file would be misleading.",
    "F": "Not analysable yet. The defects below have to be cleaned first.",
}

DIM_TEXT = {
    "completeness": "How much of the table is actually filled in. Blanks force every average and count to silently exclude rows.",
    "validity": "How consistently each column matches one coherent format. Mixed formats break parsing, sorting and joins.",
    "uniqueness": "Whether rows repeat. Duplicated rows inflate every total, average and model score.",
    "consistency": "Whether the same real-world thing is always written the same way. 'Alger' and 'ALGER ' are two categories to a computer, one to a human.",
    "type_integrity": "Whether numbers are stored as numbers. Text-typed numbers cannot be summed, averaged or plotted.",
}

ISSUE_TEXT = {
    "missing_values": "Rows with no value here. Any average or count over this column quietly ignores them, which shifts the result.",
    "wrong_type": "These look like numbers but are stored as text, so they sort alphabetically and cannot be summed.",
    "whitespace": "Invisible leading or trailing spaces. They make identical values compare as different.",
    "mixed_numerals": "Two different digit systems in one column. Anything not in Western digits fails to parse and becomes a blank.",
    "inconsistent_categories": "The same category spelled several ways. Every group-by will split it into separate buckets.",
    "mixed_date_formats": "Several date formats in one column. Sorting is wrong and date maths is impossible until they are unified.",
    "outliers": "Values far outside the normal range. They may be genuine extremes or data-entry errors — worth your eyes, not an automatic delete.",
    "impossible_value": "Values that cannot exist for this kind of field, which means the data was entered or transformed wrongly.",
    "constant_column": "Every row holds the same value, so this column tells you nothing and adds noise to any model.",
    "duplicate_rows": "Byte-identical rows. Each one double-counts in every total you compute.",
    "duplicate_keys": "An identifier that repeats. Either it is not really a key, or records were merged incorrectly.",
    "pii": "Personal data. It is kept out of everything sent to the language model, and masked in the exported file.",
    "key_integrity": "Rows with no identifier cannot be traced back to a source record or joined to another table.",
}

STAT_TEXT = {
    "pearson r": "Straight-line relationship between two numeric columns. Runs from −1 to +1; the sign is the direction.",
    "Cramér's V": "Association between two categorical columns. 0 means knowing one tells you nothing about the other, 1 means it tells you everything.",
    "η² (ANOVA)": "Share of a numeric column's variation explained by which group a row belongs to.",
}


def quality_story(q_before, q_after, grade):
    d = q_after["overall"] - q_before["overall"]
    move = (f"Cleaning moved the score up {d:.1f} points, from {q_before['overall']:.1f} to {q_after['overall']:.1f}."
            if d > 0.05 else "Cleaning left the score effectively unchanged — the defects here need your decisions, not automatic fixes.")
    return f"{move} {GRADE_TEXT.get(grade, '')}"


def relations_story(rel):
    if not rel["n_tests"]:
        return "Not enough numeric or categorical columns to test for relationships."
    return (f"Every possible column pair was tested — {rel['n_tests']} of them. Testing that many pairs "
            f"guarantees some will look significant purely by chance, so the p-values were corrected with "
            f"{rel['correction']}. {rel['discarded_as_noise']} pairs failed that correction and were thrown "
            f"away as noise; the {rel['n_significant']} below survived. Effect size, not the p-value, tells "
            f"you whether a surviving relationship is actually worth acting on.")


def paradox_story(p):
    return (f"This is the most dangerous chart shape in analytics. Looking at every row together, "
            f"{p['x']} and {p['y']} appear to move {'together' if p['overall_r'] > 0 else 'apart'}. "
            f"Split the same rows by {p['group_by']} and the relationship flips inside every group. "
            f"Acting on the headline number would push you in exactly the wrong direction.")


def types_story(counts):
    top = max(counts, key=counts.get) if counts else None
    return ("What kind of real-world thing each column holds, inferred from its values rather than its header. "
            + (f"Most columns here are '{top}'." if top else ""))


def missing_story(cols):
    worst = max(cols, key=lambda c: c["missing_rate"], default=None)
    if not worst or worst["missing_rate"] == 0:
        return "No column has missing values — nothing to impute."
    return (f"'{worst['name']}' is the emptiest column at {worst['missing_rate'] * 100:.1f}% missing. "
            "Above roughly 40% missing, imputing invents more data than it recovers, so those fixes are blocked.")


def heatmap_story():
    return ("Correlation between every pair of numeric columns. Deep teal means they rise together, deep red means "
            "one rises as the other falls, pale means no linear relationship. Correlation is not causation — and "
            "a strong cell can still be a Simpson's paradox, so check the critical findings above.")


def severity_story(counts):
    crit = counts.get("critical", 0) + counts.get("high", 0)
    return (f"{crit} of the detected issues are high or critical — those distort results if left alone. "
            "The rest are cosmetic or low-impact." if crit else
            "No high-severity issues. What remains is cosmetic.")
