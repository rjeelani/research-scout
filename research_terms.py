"""Recognise a research interest in someone's papers and profile.

A student writes "neuroscience"; a paper says "hippocampal neurons". Each list
holds phrases that clearly belong to the field. Words that turn up everywhere
("cell", "expression", "model") are left out on purpose.
"""
import re
from functools import lru_cache

RELATED = {
    "neuroscience": ["neuroscience", "neuron", "neuronal", "neural circuit", "synapse", "synaptic", "hippocampus",
                     "hippocampal", "cortex", "cortical", "brain", "neurodegeneration", "neurodegenerative",
                     "neurodevelopment", "neurodevelopmental", "neuroimaging", "glia", "astrocyte", "microglia"],
    "genomics": ["genomics", "genomic", "genome", "whole-genome sequencing", "exome", "genome-wide"],
    "genetics": ["genetics", "genetic variant", "genome-wide", "mutation", "inheritance", "heritability"],
    "transcriptomics": ["transcriptomics", "transcriptomic", "transcriptome", "RNA-seq", "RNA sequencing", "single-cell RNA"],
    "epigenetics": ["epigenetics", "epigenetic", "epigenome", "DNA methylation", "chromatin", "histone"],
    "computational biology": ["computational biology", "bioinformatics", "bioinformatic", "computational model",
                              "computational pipeline", "sequence analysis"],
    "bioinformatics": ["bioinformatics", "bioinformatic", "computational biology", "sequence analysis", "RNA-seq"],
    "machine learning": ["machine learning", "deep learning", "neural network", "artificial intelligence",
                         "random forest", "large language model", "computer vision"],
    "statistics": ["statistics", "biostatistics", "statistical model", "bayesian", "causal inference"],
    "biostatistics": ["biostatistics", "statistical method", "survival analysis", "causal inference", "bayesian"],
    "cancer": ["cancer", "tumor", "tumour", "oncology", "carcinoma", "leukemia", "lymphoma", "glioma",
               "glioblastoma", "melanoma", "metastasis", "metastatic"],
    "immunology": ["immunology", "immune", "T cell", "B cell", "antibody", "antibodies", "cytokine", "macrophage",
                   "immunotherapy", "autoimmune", "autoimmunity"],
    "cell biology": ["cell biology", "cytoskeleton", "mitosis", "autophagy", "organelle", "mitochondria",
                     "mitochondrial", "membrane trafficking", "cell cycle", "cell migration"],
    "molecular biology": ["molecular biology", "transcription factor", "gene regulation", "RNA-binding protein",
                          "protein structure", "translation initiation"],
    "developmental biology": ["developmental biology", "embryo", "embryonic", "morphogenesis", "organogenesis",
                              "cell fate", "stem cell"],
    "stem cells": ["stem cell", "pluripotent", "organoid", "regenerative medicine", "progenitor cell"],
    "microbiology": ["microbiology", "bacteria", "bacterial", "microbiome", "microbiota", "antibiotic",
                     "antimicrobial", "pathogen", "virus", "viral", "fungal"],
    "epidemiology": ["epidemiology", "epidemiological", "cohort study", "population-based"],
    "public health": ["public health", "health equity", "health policy", "population health", "population-based",
                      "health services"],
    "ecology": ["ecology", "ecological", "ecosystem", "biodiversity", "species richness", "wildlife conservation",
                "invasive species", "food web", "habitat"],
    "evolution": ["evolution", "evolutionary", "phylogeny", "phylogenetic", "natural selection"],
    "environmental science": ["environmental science", "climate change", "pollution", "pollutant", "contaminant",
                              "ecosystem", "water quality"],
    "psychology": ["psychology", "psychological", "cognition", "cognitive", "behaviour", "behavior", "psychotherapy"],
    "mental health": ["mental health", "psychiatry", "psychiatric", "depression", "depressive", "anxiety",
                      "schizophrenia", "addiction", "suicide", "psychosis"],
    "cardiology": ["cardiology", "cardiac", "cardiovascular", "heart failure", "cardiomyocyte", "myocardial", "arrhythmia"],
    "pediatrics": ["pediatrics", "pediatric", "paediatric", "children", "neonatal", "infant", "adolescent"],
    "biochemistry": ["biochemistry", "biochemical", "enzyme", "protein folding", "protein structure", "kinase"],
    "pharmacology": ["pharmacology", "pharmacological", "drug discovery", "pharmacokinetics", "drug delivery"],
    "biomedical engineering": ["biomedical engineering", "biomaterial", "tissue engineering", "medical device",
                               "microfluidic", "scaffold"],
    "medical imaging": ["medical imaging", "magnetic resonance imaging", "MRI", "ultrasound", "computed tomography",
                        "positron emission tomography"],
}
_SAME = {
    "cancer biology": "cancer", "oncology": "cancer", "cancer research": "cancer", "neurobiology": "neuroscience",
    "neurology": "neuroscience", "brain": "neuroscience", "ai": "machine learning", "deep learning": "machine learning",
    "artificial intelligence": "machine learning", "human genetics": "genetics", "molecular genetics": "genetics",
    "evolutionary biology": "evolution", "conservation biology": "ecology", "infectious disease": "microbiology",
    "infectious diseases": "microbiology", "virology": "microbiology", "psychiatry": "mental health",
    "stem cell": "stem cells", "regenerative medicine": "stem cells", "paediatrics": "pediatrics",
    "child health": "pediatrics", "heart disease": "cardiology", "global health": "public health",
}


def term_groups(interest):
    """Phrases that show an interest. "cancer genomics" gives two groups, and both must be present."""
    key = " ".join((interest or "").split()).lower()
    if not key:
        return []
    field = _SAME.get(key, key)
    if field in RELATED:
        return [list(dict.fromkeys([key, *RELATED[field]]))]
    named = [f for f in RELATED if re.search(rf"\b{re.escape(f)}\b", key)]
    named = [f for f in named if not any(f != other and f in other for other in named)]
    return [RELATED[f] for f in named] or [[key]]


@lru_cache(maxsize=512)
def _patterns(interest):
    compiled = []
    for group in term_groups(interest):
        # Longest first, so "neurodegenerative" is reported rather than a shorter neighbour.
        parts = [re.escape(t).replace(r"\ ", r"[\s-]+").replace(r"\-", r"[\s-]?")
                 for t in sorted(group, key=len, reverse=True)]
        compiled.append(re.compile(rf"(?<!\w)(?:{'|'.join(parts)})s?(?!\w)", re.I))
    return compiled


def find(interest, text):
    """The phrase in `text` that shows this interest, or ''."""
    hits = [p.search(text or "") for p in _patterns(interest)]
    return hits[0][0] if hits and all(hits) else ""


def about(interest, headline, body=""):
    """Like find(), but a passing mention does not count: every part of the interest must be in the
    headline (title, keywords) or come up at least twice in the body."""
    phrase = ""
    patterns = _patterns(interest)
    for pattern in patterns:
        hit = pattern.search(headline or "")
        if not hit:
            hits = list(pattern.finditer(body or ""))
            if len(hits) < 2:
                return ""
            hit = hits[0]
        phrase = phrase or hit[0]
    return phrase
