"use client";

import { Field, SaveBar } from "@/components/settings/Field";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { Slider } from "@/components/ui/switch";
import { useSettingsForm } from "@/hooks/useSettingsForm";
import { api } from "@/services/api";
import type { Personality, Profile } from "@/types/api";

const TRAITS: { key: "warmth" | "humor" | "formality" | "expressiveness"; label: string; low: string; high: string }[] = [
  { key: "warmth", label: "Ấm áp / Warmth", low: "Điềm tĩnh", high: "Rất ấm áp" },
  { key: "humor", label: "Hài hước / Humor", low: "Nghiêm túc", high: "Hay đùa" },
  { key: "formality", label: "Trang trọng / Formality", low: "Thân mật", high: "Lịch sự" },
  { key: "expressiveness", label: "Biểu cảm / Expressiveness", low: "Nhẹ nhàng", high: "Sôi nổi" },
];

export default function PersonalityPage() {
  const p = useSettingsForm<Personality>(api.getPersonality, api.updatePersonality);
  const u = useSettingsForm<Profile>(api.getProfile, api.updateProfile);
  if (!p.draft || !u.draft) return <p className="text-sm text-muted-foreground">…</p>;
  const d = p.draft;
  const prof = u.draft;

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Bạn đồng hành / Your companion</CardTitle>
          <CardDescription>How Mai talks with you. Changes apply from the next message.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-5 md:grid-cols-2">
          <Field label="Tên / Name" htmlFor="name">
            <Input id="name" value={d.name} maxLength={60} onChange={(e) => p.set("name", e.target.value)} />
          </Field>
          <Field label="Mai tự xưng là / Mai refers to herself as" htmlFor="pronoun" hint="Vietnamese self-pronoun">
            <Select id="pronoun" value={d.self_pronoun_vi} onChange={(e) => p.set("self_pronoun_vi", e.target.value as Personality["self_pronoun_vi"])}>
              {["mình", "em", "tớ", "tôi", "chị", "anh"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </Select>
          </Field>
          <Field label="Ngôn ngữ ưu tiên / Preferred language" htmlFor="lang" hint="Auto follows the language you write or speak in.">
            <Select id="lang" value={d.preferred_language} onChange={(e) => p.set("preferred_language", e.target.value as Personality["preferred_language"])}>
              <option value="auto">Auto</option>
              <option value="vi">Tiếng Việt</option>
              <option value="en">English</option>
            </Select>
          </Field>
          <Field label="Độ dài câu trả lời / Reply length" htmlFor="len">
            <Select id="len" value={d.response_length} onChange={(e) => p.set("response_length", e.target.value as Personality["response_length"])}>
              <option value="short">Ngắn / Short</option>
              <option value="medium">Vừa / Medium</option>
              <option value="long">Dài / Long</option>
            </Select>
          </Field>
          {TRAITS.map((t) => (
            <Field key={t.key} label={t.label}>
              <Slider value={[d[t.key]]} min={0} max={1} step={0.05} onValueChange={([v]) => p.set(t.key, v ?? d[t.key])} aria-label={t.label} />
              <div className="flex justify-between text-xs text-muted-foreground">
                <span>{t.low}</span>
                <span>{t.high}</span>
              </div>
            </Field>
          ))}
          <div className="md:col-span-2">
            <Field label="Phong cách / Communication style" htmlFor="style">
              <Input
                id="style"
                value={d.communication_style ?? ""}
                maxLength={500}
                placeholder="e.g. gentle, curious, encouraging"
                onChange={(e) => p.set("communication_style", e.target.value || null)}
              />
            </Field>
          </div>
          <div className="md:col-span-2">
            <Field label="Hướng dẫn thêm / Custom instructions" htmlFor="ci" hint="Anything else Mai should keep in mind.">
              <Textarea
                id="ci"
                value={d.custom_instructions ?? ""}
                maxLength={1500}
                onChange={(e) => p.set("custom_instructions", e.target.value || null)}
              />
            </Field>
          </div>
        </CardContent>
      </Card>
      <SaveBar dirty={p.dirty} saving={p.saving} onSave={p.submit} onReset={p.reset} />

      <Card>
        <CardHeader>
          <CardTitle>Về bạn / About you</CardTitle>
          <CardDescription>Mai also learns these from conversations; anything you set here takes priority.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-5 md:grid-cols-2">
          <Field label="Mai gọi bạn là / Call me" htmlFor="pn">
            <Input id="pn" value={prof.preferred_name ?? ""} maxLength={120} onChange={(e) => u.set("preferred_name", e.target.value || null)} />
          </Field>
          <Field label="Xưng hô / How Mai addresses you" htmlFor="af" hint="e.g. bạn, anh, chị, em">
            <Input id="af" value={prof.address_form ?? ""} maxLength={32} onChange={(e) => u.set("address_form", e.target.value || null)} />
          </Field>
          <Field label="Nghề nghiệp / Occupation" htmlFor="occ">
            <Input id="occ" value={prof.occupation ?? ""} maxLength={200} onChange={(e) => u.set("occupation", e.target.value || null)} />
          </Field>
          <Field label="Nơi sống / Location" htmlFor="loc">
            <Input id="loc" value={prof.location ?? ""} maxLength={200} onChange={(e) => u.set("location", e.target.value || null)} />
          </Field>
          <Field label="Múi giờ / Time zone" htmlFor="tz" hint="IANA name, e.g. Asia/Ho_Chi_Minh">
            <Input id="tz" value={prof.timezone ?? ""} maxLength={64} onChange={(e) => u.set("timezone", e.target.value || null)} />
          </Field>
          <Field label="Sở thích / Interests" htmlFor="int" hint="Comma-separated">
            <Input
              id="int"
              value={prof.interests.join(", ")}
              onChange={(e) =>
                u.set(
                  "interests",
                  e.target.value
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                )
              }
            />
          </Field>
        </CardContent>
      </Card>
      <SaveBar dirty={u.dirty} saving={u.saving} onSave={u.submit} onReset={u.reset} />
    </div>
  );
}
