"""
云端配置文件
所有可变参数集中在这里，方便修改

数据库切换：
- 默认使用 SQLite（零配置，文件存储，适合开发调试）
- 生产环境可切换为 MySQL（需自行安装并修改下方配置）
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 加载 .env 文件（如果存在）
load_dotenv()

# ========== 数据库配置 ==========
# 默认 SQLite：不需要安装任何数据库软件，数据存在 server/turbine.db 文件中
USE_SQLITE = os.getenv("USE_SQLITE", "true").lower() in ("true", "1", "yes")

if USE_SQLITE:
    # SQLite 配置：数据保存在 server 目录下的 turbine.db
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./turbine.db")
else:
    # MySQL 配置：需自行安装 MySQL 并创建数据库
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = int(os.getenv("DB_PORT", 3306))
    DB_USER = os.getenv("DB_USER", "turbine")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "turbine1234")
    DB_NAME = os.getenv("DB_NAME", "turbine_db")
    DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"

# ========== 服务配置 ==========
# cloud 保持云端认证与演示设备初始化；local 仅由本机回环启动器使用
DEPLOYMENT_MODE = os.getenv("DEPLOYMENT_MODE", "cloud")
IS_LOCAL_DEPLOYMENT = DEPLOYMENT_MODE == "local"
API_HOST = (
    "127.0.0.1" if IS_LOCAL_DEPLOYMENT else os.getenv("API_HOST", "0.0.0.0")
)
API_PORT = int(os.getenv("API_PORT", 8000))
CORS_ORIGINS = [
    item.strip()
    for item in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://8.137.96.104,null",
    ).split(",")
    if item.strip()
]

# ========== 分析服务配置 ==========
ANALYZE_INTERVAL_SECONDS = 30  # 每 30 秒执行一次分析
SENSOR_SAMPLE_RATE = int(os.getenv("SENSOR_SAMPLE_RATE", "25600"))  # 采样率 Hz
SENSOR_WINDOW_SECONDS = int(
    os.getenv("SENSOR_WINDOW_SECONDS", "10")
)  # 每次上传时长（秒）
# 后台自动诊断默认去噪方法：wavelet(推荐) / none / vmd
ANALYZE_DENOISE_METHOD = os.getenv("ANALYZE_DENOISE_METHOD", "wavelet")
DC24_DIAGNOSIS_WINDOW_SECONDS = float(
    os.getenv("DC24_DIAGNOSIS_WINDOW_SECONDS", "5")
)  # DC24 采集完成后自动诊断的窗口秒数
DC24_REMOTE_START_TIMEOUT_SECONDS = int(os.getenv("DC24_REMOTE_START_TIMEOUT_SECONDS", "60"))
DC24_CHANNELS = tuple(
    int(item.strip()) for item in os.getenv("DC24_CHANNELS", "1,2,3,4").split(",")
)  # 可供采集任务启用的真实通道号；硬件帧仍固定保存四路
DC24_DIAGNOSIS_PROFILE = os.getenv("DC24_DIAGNOSIS_PROFILE", "cqu")

# ========== 设备配置 ==========
DEVICE_ID = "WTG-001"
DEVICE_NAME = "风机齿轮箱 #1"

# ========== 神经网络配置 ==========
NN_ENABLED = os.getenv("NN_ENABLED", "false").lower() in ("true", "1", "yes")
_NN_DIRECTORY = Path(__file__).resolve().parents[2] / "models" / "o9_cqu"
NN_MODEL_PATH = Path(os.getenv("NN_MODEL_PATH", str(_NN_DIRECTORY / "model.onnx")))
NN_METADATA_PATH = Path(os.getenv("NN_METADATA_PATH", str(NN_MODEL_PATH.with_suffix(".json"))))
NN_BATCH_SIZE = int(os.getenv("NN_BATCH_SIZE", "8"))
NN_THREADS = 1  # 云端推理固定单核，环境变量不得扩大线程数
NN_MAX_WINDOWS_PER_CHANNEL = int(os.getenv("NN_MAX_WINDOWS_PER_CHANNEL", "64"))
DIAGNOSIS_CALIBRATION_PATH = Path(os.getenv("DIAGNOSIS_CALIBRATION_PATH", str(_NN_DIRECTORY / "traditional_calibration.json")))

# ========== 认证配置 ==========
# 网页访问密码（通过 .env 修改，默认为 admin123）
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
# JWT 签名密钥（生产环境请务必修改为随机长字符串）
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-please")

# ========== 边端认证 ==========
# 边端 API Key（云端和边端必须一致，通过 .env 修改）
EDGE_API_KEY = os.getenv("EDGE_API_KEY", "turbine-edge-secret")

# ========== 诊断权重配置 ==========
# 健康度扣分权重：可通过 .env 或此处调整
# 权重越高，对应指标异常时扣分越重
DIAGNOSIS_WEIGHTS = {
    # 时域指标权重
    "kurtosis": float(os.getenv("DW_KURTOSIS", "1.0")),
    "crest_factor": float(os.getenv("DW_CREST_FACTOR", "0.8")),
    "rms": float(os.getenv("DW_RMS", "0.6")),
    "peak": float(os.getenv("DW_PEAK", "0.5")),
    # 频域指标权重
    "bpfo": float(os.getenv("DW_BPFO", "1.2")),
    "bpfi": float(os.getenv("DW_BPFI", "1.2")),
    "bsf": float(os.getenv("DW_BSF", "1.0")),
    # 齿轮指标权重
    "fm4": float(os.getenv("DW_FM4", "0.8")),
    "ser": float(os.getenv("DW_SER", "0.9")),
    "car": float(os.getenv("DW_CAR", "0.7")),
    "gear_sideband": float(os.getenv("DW_GEAR_SIDEBAND", "0.8")),
    # 特殊指标权重
    "scoh_evidence": float(os.getenv("DW_SCOH_EVIDENCE", "0.8")),
    "ds_conflict": float(os.getenv("DW_DS_CONFLICT", "8")),
}
