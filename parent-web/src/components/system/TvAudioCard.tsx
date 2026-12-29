import { Bell, Music, Power, Timer, Volume2 } from "lucide-react";
import type { SystemSettings } from "../../types";
import { NumberInput } from "../NumberInput";

interface TvAudioCardProps {
  draft: SystemSettings;
  patchDraft: (partial: Partial<SystemSettings>) => void;
}

export function TvAudioCard({ draft, patchDraft }: TvAudioCardProps) {
  return (
    <div className="pipo-card">
      <h2 className="card-title">
        <span className="card-title-inline">
          <Volume2 size={15} color="var(--text-muted)" />
          TV &amp; Âm thanh
        </span>
      </h2>
      <div className="grid-3" style={{ marginBottom: 10 }}>
        <div className="grid-item">
          <label className="field-label" htmlFor="sys-warn1">
            Cảnh báo 1 (p)
          </label>
          <NumberInput
            id="sys-warn1"
            min={1}
            max={30}
            fallback={5}
            className="pipo-input pipo-input-sm"
            value={draft.warn1_min}
            onChange={(n) => patchDraft({ warn1_min: n })}
          />
        </div>
        <div className="grid-item">
          <label className="field-label" htmlFor="sys-warn2">
            Cảnh báo 2 (p)
          </label>
          <NumberInput
            id="sys-warn2"
            min={1}
            max={15}
            fallback={1}
            className="pipo-input pipo-input-sm"
            value={draft.warn2_min}
            onChange={(n) => patchDraft({ warn2_min: n })}
          />
        </div>
        <div className="grid-item">
          <label className="field-label" htmlFor="sys-standby">
            Standby (s)
          </label>
          <NumberInput
            id="sys-standby"
            min={10}
            max={600}
            fallback={60}
            className="pipo-input pipo-input-sm"
            value={draft.standby_sec}
            onChange={(n) => patchDraft({ standby_sec: n })}
          />
        </div>
      </div>
      <div className="group-rows">
        <div className="row-item">
          <div className="row-left">
            <span className="icon-sq blue">
              <Timer size={15} />
            </span>
            <span className="row-label">Mini-timer góc màn hình</span>
          </div>
          <button
            type="button"
            className={`toggle ${draft.show_mini_timer ? "on" : ""}`}
            onClick={() => patchDraft({ show_mini_timer: !draft.show_mini_timer })}
          />
        </div>
        <div className="row-item">
          <div className="row-left">
            <span className="icon-sq pink">
              <Music size={15} />
            </span>
            <span className="row-label">Âm thanh vui nhộn (SFX)</span>
          </div>
          <button
            type="button"
            className={`toggle ${draft.sfx_enabled ? "on" : ""}`}
            onClick={() => patchDraft({ sfx_enabled: !draft.sfx_enabled })}
          />
        </div>
        <div className="row-item">
          <div className="row-left">
            <span className="icon-sq orange">
              <Volume2 size={15} />
            </span>
            <span className="row-label">Tự đọc câu hỏi bài tập</span>
          </div>
          <button
            type="button"
            className={`toggle ${draft.tts_read_questions ? "on" : ""}`}
            onClick={() => patchDraft({ tts_read_questions: !draft.tts_read_questions })}
          />
        </div>
        <div className="row-item">
          <div className="row-left">
            <span className="icon-sq blue">
              <Volume2 size={15} />
            </span>
            <span className="row-label">Đọc giải thích khi trả lời sai</span>
          </div>
          <button
            type="button"
            className={`toggle ${(draft.tts_read_explain ?? true) ? "on" : ""}`}
            onClick={() =>
              patchDraft({ tts_read_explain: !(draft.tts_read_explain ?? true) })
            }
          />
        </div>
        <div className="row-item">
          <div className="row-left">
            <span className="icon-sq green">
              <Bell size={15} />
            </span>
            <span className="row-label">Đọc cảnh báo bằng giọng nói</span>
          </div>
          <button
            type="button"
            className={`toggle ${draft.tts_warning ? "on" : ""}`}
            onClick={() => patchDraft({ tts_warning: !draft.tts_warning })}
          />
        </div>
        <div className="row-item">
          <div className="row-left">
            <span className="icon-sq rose">
              <Power size={15} />
            </span>
            <span className="row-label">Tự tắt TV qua HDMI-CEC</span>
          </div>
          <button
            type="button"
            className={`toggle ${draft.hdmi_cec_enabled ? "on" : ""}`}
            onClick={() => patchDraft({ hdmi_cec_enabled: !draft.hdmi_cec_enabled })}
          />
        </div>
      </div>
    </div>
  );
}
