"""SPV MCP sunucusu başlatıcısı (stdio). Claude Code / Codex yapılandırmasına bu dosya eklenir."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from spv.mcp_adapter import serve  # noqa: E402

serve()
