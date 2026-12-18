"""AI Copilot: retrieval-augmented answers over road-maintenance documents.

Pipeline: extract -> chunk -> embed -> store -> retrieve -> (optional) generate -> validate citations.
The language model only explains and drafts; it never decides severity or priority.
"""
