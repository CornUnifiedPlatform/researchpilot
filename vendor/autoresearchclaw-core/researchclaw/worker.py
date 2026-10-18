"""Entry point for a single trusted stage; stdout is never an IPC protocol."""

import json
import logging
import sys
import traceback
from pathlib import Path

from researchclaw.ports import PipeChannel, PortError, RuntimePort, bind, receive, send
from researchclaw.pipeline.stages import Stage
from researchclaw.provenance import snapshot


def main():
    channel = PipeChannel(int(sys.argv[1]), int(sys.argv[2]))
    frame = receive(channel)
    if frame.get("type") != "context":
        raise ValueError("Missing stage context")
    context = frame["context"]
    provenance = snapshot()
    stage_dir = Path(context["workspace"]) / f"stage-{int(Stage[context['stage'].upper()]):02d}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    (stage_dir / "core-provenance.json").write_text(
        json.dumps(provenance, indent=2), encoding="utf-8"
    )
    context["core_provenance"] = {key: value for key, value in provenance.items() if key != "files"}
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    bind(RuntimePort(channel, context))
    try:
        from researchclaw.facade import run_stage

        result = run_stage(context)
        result["core_provenance"] = context["core_provenance"]
        send(channel, {"type": "result", "result": result})
    except BaseException as exc:
        traceback.print_exc(file=sys.stderr)
        error = (
            exc.error
            if isinstance(exc, PortError)
            else {"code": "core_stage_failed", "message": str(exc), "recoverable": True}
        )
        from researchclaw.facade import _outputs

        stage_dir = Path(context["workspace"]) / f"stage-{int(Stage[context['stage'].upper()]):02d}"
        error.setdefault("outputs", _outputs(stage_dir))
        if error.get("result"):
            error["result"].setdefault("outputs", []).extend(error["outputs"])
        diagnostic = Path(context["workspace"]) / "core-error.json"
        diagnostic.write_text(json.dumps(error, ensure_ascii=False, indent=2), encoding="utf-8")
        send(channel, {"type": "error", "error": error})
    finally:
        channel.close()


if __name__ == "__main__":
    main()
