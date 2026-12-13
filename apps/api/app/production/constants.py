"""제작(production) 파일 이름·기본값. service 와 나눠 쓴 모듈들이 함께 씀."""

TTS_AUDIO_FILENAME = "output_1.2x.wav"
RAW_STT_FILENAME = "raw_stt.json"
SCENE_DATA_FILENAME = "scene_data.json"
CONCEPT_KIT_FILENAME = "concept_kit.json"
VIDEO_SCENES_FILENAME = "video_scenes.json"
CHARACTER_REF_FILENAME = "character_ref.png"
CHARACTER_META_FILENAME = "character_meta.json"
SCENES_DIR_NAME = "scenes"
FPS = 30
SPEED_RATE = 1.4

SCENE_TRANSITION_KEYWORDS = [
    "하지만", "결론은", "근데", "자 ", "그럼", "여기서부터", 
    "만약", "마지막으로", "첫 번째", "두 번째", "진짜 무서운 건",
    "놀라운 건", "단순히", "그럼 AI", "그럼 에이아이"
]

MODEL_ALIAS_MAP = {
    "grok_imagine_1_5_lite": "grok_video_v15_lite",
    "grok_imagine1_5_lite": "grok_video_v15_lite",
    "grok_1_5_lite": "grok_video_v15_lite",
    "grok_video_v15": "grok_video_v15_lite",
    "minimax": "minimax_h3",
    "minimax_h3_lite": "minimax_h3",
    "gpt_image_2": "gpt_image_2_6",
}

PRODUCT_REF_PREFIX = "prodref_"
