from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    # Voice clients want short answers; text clients may not.
    voice_mode: bool = False

    @field_validator("query")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        # A blank question would cost an embedding and a generation call for nothing.
        if not v.strip():
            raise ValueError("query is blank")
        return v
