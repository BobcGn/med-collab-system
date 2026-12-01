from pydantic import BaseModel, ConfigDict, Field

MAX_RESEARCH_ENCODED_BYTES = 16 * 1024 * 1024
MAX_RESEARCH_DECODED_BYTES = 10 * 1024 * 1024


class ResearchSegmentationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    image_data_url: str = Field(min_length=1, max_length=MAX_RESEARCH_ENCODED_BYTES)
