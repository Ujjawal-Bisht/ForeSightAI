"""Run the bounded Stage 2 review-feature pilot."""

from hashlib import sha256
from time import monotonic

from django.core.management.base import BaseCommand, CommandError
from google.genai.errors import APIError
from sqlalchemy.exc import SQLAlchemyError

from foresightai.config import configuration as config
from foresightai.feature_extraction.embeddings import SentenceEmbeddingModel
from foresightai.feature_extraction.llm_client import GeminiClient
from foresightai.feature_extraction.llm_extractor import LLMExtractor, load_extraction_prompt
from foresightai.feature_extraction.pilot import run_feature_pilot


class Command(BaseCommand):
    help = "Extract and embed features for the first N eligible stored reviews."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--model", default=config.LLM_MODEL)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 500:
            raise CommandError("The pilot limit must be between 1 and 500 reviews.")
        if not config.GOOGLE_API_KEY:
            raise CommandError("Configure GEMINI_API_KEY before running the feature pilot.")

        from foresightai.database.connection import engine

        model = options["model"]
        started = monotonic()
        try:
            prompt = load_extraction_prompt(
                config.BASE_DIR / "prompts" / "feature_extraction" / "review_feature_extraction.txt"
            )
            version_inputs = (
                model, config.LLM_THINKING_LEVEL, config.FEATURE_EXTRACTION_MAX_OUTPUT_TOKENS, prompt
            )
            version = "v1-" + sha256(repr(version_inputs).encode()).hexdigest()[:32]
            client = GeminiClient(
                api_key=config.GOOGLE_API_KEY,
                model=model,
                thinking_level=config.LLM_THINKING_LEVEL,
                max_output_tokens=config.FEATURE_EXTRACTION_MAX_OUTPUT_TOKENS,
            )
            extractor = LLMExtractor(client.generate, prompt, config.LLM_MAX_RETRIES)
            embedder = SentenceEmbeddingModel()
            stats = run_feature_pilot(engine, extractor, embedder, version, limit)
        except (APIError, SQLAlchemyError, OSError, RuntimeError, ValueError) as exc:
            status = f" ({exc.code})" if isinstance(exc, APIError) else ""
            raise CommandError(
                f"Feature pilot stopped: {type(exc).__name__}{status}. "
                "Rerun with the same options to resume."
            ) from None

        self.stdout.write(
            f"Model {model}, extraction {version}, embedding {embedder.model_name}, "
            f"elapsed {monotonic() - started:.1f}s: {stats}"
        )
