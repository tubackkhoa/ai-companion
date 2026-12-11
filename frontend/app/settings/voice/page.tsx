"use client";

import { Play } from "lucide-react";
import { useEffect, useState } from "react";

import { Field, SaveBar } from "@/components/settings/Field";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Slider } from "@/components/ui/switch";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { useSpeech } from "@/hooks/useSpeech";
import { api } from "@/services/api";
import type { Level, VoiceSettings, VoicesOut } from "@/types/api";

const LEVELS: { value: Level; label: string }[] = [
  { value: "low", label: "Thấp / Low" },
  { value: "medium", label: "Vừa / Medium" },
  { value: "high", label: "Cao / High" },
];

export default function VoicePage() {
  const f = useSettingsForm<VoiceSettings>(api.getVoiceSettings, api.updateVoiceSettings);
  const [voices, setVoices] = useState<VoicesOut | null>(null);
  const speech = useSpeech();

  useEffect(() => {
    api
      .listVoices()
      .then(setVoices)
      .catch(() => setVoices({ voices: [], default: "", available: false }));
  }, []);

  if (!f.draft) return <p className="text-sm text-muted-foreground">…</p>;
  const d = f.draft;

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Giọng nói / Voice</CardTitle>
          <CardDescription>
            Speech runs locally (VieNeu TTS). It is tuned for Vietnamese; English is spoken with a Vietnamese accent.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-5 md:grid-cols-2">
          <Field label="Giọng / Voice" htmlFor="voice" hint={voices && !voices.available ? "Speech server offline — start it with `make inference`." : undefined}>
            <div className="flex gap-2">
              <Select id="voice" value={d.voice ?? voices?.default ?? ""} onChange={(e) => f.set("voice", e.target.value || null)}>
                {(voices?.voices ?? []).map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                    {v.gender ? ` · ${v.gender === "female" ? "nữ" : "nam"}` : ""}
                    {v.accent ? ` · ${v.accent}` : ""}
                  </option>
                ))}
                {!voices?.voices.length && <option value={d.voice ?? ""}>{d.voice ?? "Default"}</option>}
              </Select>
              <Button variant="outline" size="icon" aria-label="Preview voice" onClick={() => void speech.speak("Chào bạn, mình là Mai. Hôm nay bạn thế nào?")}>
                <Play />
              </Button>
            </div>
          </Field>
          <Field label={`Tốc độ / Speed · ${d.speed.toFixed(2)}×`}>
            <Slider value={[d.speed]} min={0.7} max={1.4} step={0.05} onValueChange={([v]) => f.set("speed", v ?? d.speed)} aria-label="Speech speed" />
          </Field>
          <Field label="Chế độ trả lời / Reply mode (text chat)" htmlFor="rm" hint="Read text replies aloud automatically.">
            <Select id="rm" value={d.response_mode} onChange={(e) => f.set("response_mode", e.target.value as VoiceSettings["response_mode"])}>
              <option value="text">Chỉ chữ / Text only</option>
              <option value="both">Chữ + giọng / Text + voice</option>
              <option value="voice">Ưu tiên giọng / Voice first</option>
            </Select>
          </Field>
          <Field label="Ngôn ngữ nhận dạng / Speech recognition language" htmlFor="stt" hint="Auto handles Vietnamese, English and mixing both.">
            <Select id="stt" value={d.stt_language} onChange={(e) => f.set("stt_language", e.target.value as VoiceSettings["stt_language"])}>
              <option value="auto">Auto</option>
              <option value="vi">Tiếng Việt</option>
              <option value="en">English</option>
            </Select>
          </Field>
          <Field label="Độ nhạy ngắt lời / Interruption sensitivity" htmlFor="is" hint="High: Mai stops as soon as you start talking.">
            <Select id="is" value={d.interruption_sensitivity} onChange={(e) => f.set("interruption_sensitivity", e.target.value as Level)}>
              {LEVELS.map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Kiên nhẫn chờ / Pause patience" htmlFor="ep" hint="High: Mai waits longer when you pause mid-sentence.">
            <Select id="ep" value={d.endpointing_patience} onChange={(e) => f.set("endpointing_patience", e.target.value as Level)}>
              {LEVELS.map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </Select>
          </Field>
        </CardContent>
      </Card>
      <SaveBar dirty={f.dirty} saving={f.saving} onSave={f.submit} onReset={f.reset} />
    </div>
  );
}
