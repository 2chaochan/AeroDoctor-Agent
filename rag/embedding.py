"""Small reproducible lexical baseline; explicitly not a BGE semantic encoder."""
import re
from collections import Counter

def tokens(text):
    return re.findall(r"[a-z][a-z0-9]+", text.lower())

def counts(text):
    return Counter(tokens(text))
