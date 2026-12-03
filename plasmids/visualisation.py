"""Visualisation d'une séquence de plasmide avec ses annotations."""
import hashlib
from html import escape
import re
from django.utils.safestring import mark_safe

LINE_WIDTH = 60

# Couleurs par type de feature
TYPE_COLORS = {
    "CDS": "#bfdbfe",
    "gene": "#bfdbfe",
    "promoter": "#bbf7d0",
    "terminator": "#fecaca",
    "rep_origin": "#e9d5ff",
    "primer_bind": "#fde68a",
    "misc_feature": "#e5e7eb",
    "regulatory": "#a7f3d0",
    "protein_bind": "#fbcfe8",
    "misc_recomb": "#fed7aa",
}
FALLBACK_COLORS = ["#a5f3fc", "#fef08a", "#ddd6fe", "#fecdd3", "#d9f99d", "#fdba74"]

# Règles appliquées aux misc_feature, dans cet ordre
REGLES_LABEL = [
    (r"terminator", "terminator"),
    (r"promoter|^TATA box$", "promoter"),
    (r"ribosome binding site|^RBS$", "RBS"),
    (r"^ColE1$", "rep_origin"),
    (r"^(AmpR|CamR|KanR|sfGFP|mScarlet|NLS)$", "CDS"),
    (r"^(TetO|LacO)$", "protein_bind"),
    (r" (FP|RP)$", "primer_bind"),
]


def type_affiche(annotation):
    if annotation.feature_type != "misc_feature":
        return annotation.feature_type
    for motif, nouveau_type in REGLES_LABEL:
        if re.search(motif, annotation.label.strip(), re.IGNORECASE):
            return nouveau_type
    return "misc_feature"


def color_for_type(feature_type):
    if feature_type in TYPE_COLORS:
        return TYPE_COLORS[feature_type]
    h = int(hashlib.md5(feature_type.encode()).hexdigest(), 16)
    return FALLBACK_COLORS[h % len(FALLBACK_COLORS)]


def build_sequence_view(sequence, annotations, width=LINE_WIDTH):
    n = len(sequence)
    annotations = list(annotations)
    owner = [None] * n
    # Les plus longues d'abord : les plus courtes les recouvrent.
    for idx in sorted(
        range(len(annotations)),
        key=lambda i: annotations[i].end - annotations[i].start,
        reverse=True,
    ):
        a = annotations[idx]
        for pos in range(max(a.start, 0), min(a.end, n)):
            owner[pos] = idx

    lines = []
    for line_start in range(0, n, width):
        line_end = min(line_start + width, n)
        parts = []
        pos = line_start
        while pos < line_end:
            cur = owner[pos]
            run_end = pos + 1
            while run_end < line_end and owner[run_end] == cur:
                run_end += 1
            text = escape(sequence[pos:run_end])
            if cur is None:
                parts.append(text)
            else:
                a = annotations[cur]
                style = "background:%s;" % color_for_type(a.feature_type)
                if a.strand == -1:
                    style += "font-style:italic;"
                title = escape(
                    "%s %s (%d..%d, brin %s)"
                    % (
                        a.feature_type,
                        a.label,
                        a.start + 1,
                        a.end,
                        "−" if a.strand == -1 else "+",
                    ),
                    quote=True,
                )
                parts.append(
                    '<span style="%s" title="%s">%s</span>' % (style, title, text)
                )
            pos = run_end
        lines.append(
            mark_safe(
                '<span class="seq-pos">%*d</span> %s' % (7, line_start + 1, "".join(parts))
            )
        )

    types = sorted({a.feature_type for a in annotations})
    legend = [(t, color_for_type(t)) for t in types]
    return lines, legend