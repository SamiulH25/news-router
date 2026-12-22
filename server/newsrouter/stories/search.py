from sqlalchemy import Select, func, select, text

from newsrouter.models import Article

_ENGLISH = text("'english'::regconfig")


def matching_stories(query: str) -> Select[tuple[int]]:
    """Ids of stories with a headline matching a web-style query: words, "phrases", or, -not."""
    return select(Article.story_id).where(
        Article.story_id.is_not(None),
        func.to_tsvector(_ENGLISH, Article.title).op("@@")(
            func.websearch_to_tsquery(_ENGLISH, query)
        ),
    )
