import {
  DropdownItem,
  Field,
  PanelSection,
  PanelSectionRow,
  ToggleField,
} from "@decky/ui";
import { callable, definePlugin } from "@decky/api";
import { useEffect, useState } from "react";
import { FaBolt } from "react-icons/fa";

type Mode = "auto" | "limit" | "full";
type Supply = "charging" | "battery" | "direct" | "idle";

type Display = {
  stored: string;
  effective: string;
  default: string;
  flipped: boolean;
};

type State = {
  version: string;
  mode: Mode;
  label: string;
  threshold: number;
  floor: number;
  ingame: boolean;
  hint: string;
  eff: "limit" | "full";
  end: number;
  start: number;
  capacity: number;
  status: string;
  temp: number;
  online: boolean;
  bat_ma: number;
  bat_w: number;
  usb_w: number;
  total_w: number;
  supply: Supply;
  display?: Display;
};

const getState = callable<[], State>("get_state");
const setMode = callable<[mode: string], State>("set_mode");
const setThreshold = callable<[value: number], State>("set_threshold");
const setFlip = callable<[enabled: boolean], State>("set_flip");

const THRESHOLDS = [80, 70, 55];
// The EC clamps end_threshold to >= 55 and start_threshold to >= 50, so 40% is not offered.
const floorOf = (v: number) => Math.max(50, v - 10);

function supplyText(s: State): string {
  switch (s.supply) {
    case "charging":
      return `充电中 · 电池 ${Math.abs(s.bat_w).toFixed(1)} W · 电源 ${s.usb_w.toFixed(1)} W`;
    case "direct":
      return `直供电（电池悬浮不充不放）· 电源 ${s.usb_w.toFixed(1)} W`;
    case "battery":
      return `电池放电 ${Math.abs(s.bat_w).toFixed(1)} W`;
    default:
      return s.online ? "未接电源" : "未接电源";
  }
}

function totalText(s: State): string {
  if (s.bat_w >= 0) {
    return `≈ ${s.total_w.toFixed(1)} W · 电源 ${s.usb_w.toFixed(1)} W − 充入 ${s.bat_w.toFixed(1)} W`;
  }
  return `≈ ${s.total_w.toFixed(1)} W · 电源 ${s.usb_w.toFixed(1)} W + 电池补 ${Math.abs(
    s.bat_w,
  ).toFixed(1)} W（缺口）`;
}

function Content() {
  const [state, setState] = useState<State | null>(null);
  const [busy, setBusy] = useState(false);
  const [flipBusy, setFlipBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    const refresh = async () => {
      try {
        const next = await getState();
        if (alive) setState(next);
      } catch (err) {
        console.error("[direct-power] get_state failed", err);
      }
    };
    refresh();
    const id = window.setInterval(refresh, 5000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  const thr = state?.threshold ?? 80;
  const floor = state?.floor ?? floorOf(thr);
  const flipped = state?.display?.flipped ?? false;

  const MODE_OPTIONS = [
    { data: "auto", label: `自动：游戏中限制在 ${thr}%，主界面充到 100%` },
    { data: "limit", label: `按阈值：始终限制在 ${thr}%（低于 ${floor}% 才补）` },
    { data: "full", label: "始终充满：一直充到 100%" },
  ];

  const THR_OPTIONS = THRESHOLDS.map((v) => ({
    data: String(v),
    label: v === 55 ? "55%（EC 固件硬下限，低于 50% 才补电）" : `${v}%（低于 ${floorOf(v)}% 才补电）`,
  }));

  const apply = async (fn: () => Promise<State>) => {
    setBusy(true);
    try {
      setState(await fn());
    } catch (err) {
      console.error("[direct-power] apply failed", err);
    } finally {
      setBusy(false);
    }
  };

  const onPickMode = (mode: Mode) => {
    if (!state || mode === state.mode) return;
    void apply(() => setMode(mode));
  };

  const onPickThr = (value: string) => {
    const n = Number(value);
    if (!state || n === state.threshold) return;
    void apply(() => setThreshold(n));
  };

  const onFlip = (enabled: boolean) => {
    if (flipBusy) return;
    setFlipBusy(true);
    setFlip(enabled)
      .then((next) => setState(next))
      .catch((err) => console.error("[direct-power] set_flip failed", err))
      .finally(() => window.setTimeout(() => setFlipBusy(false), 4000));
  };

  const policy = !state
    ? "读取中…"
    : state.eff === "limit"
      ? `限制在 ${state.threshold}%`
      : "充到 100%";
  const context = !state
    ? ""
    : state.mode === "auto"
      ? state.ingame
        ? " · 检测到游戏运行"
        : " · 主界面"
      : "";

  return (
    <>
      <PanelSection title="旁路供电">
        <PanelSectionRow>
          <DropdownItem
            label="充电策略"
            description={state ? state.label : "读取中…"}
            rgOptions={MODE_OPTIONS}
            selectedOption={state?.mode ?? "auto"}
            disabled={busy || !state}
            onChange={(opt) => onPickMode(opt.data as Mode)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <DropdownItem
            label="直充阈值"
            description="游戏运行时的电量上限，复充点自动低 10%"
            rgOptions={THR_OPTIONS}
            selectedOption={String(thr)}
            disabled={busy || !state}
            onChange={(opt) => onPickThr(String(opt.data))}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="当前生效" childrenLayout="below">
            {policy + context}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="供电" childrenLayout="below">
            {state ? supplyText(state) : "—"}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="整机功率" childrenLayout="below">
            {state ? totalText(state) : "—"}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="电池" childrenLayout="below">
            {state
              ? `上限 ${state.end}% · 复充 ${state.start}% · 当前 ${state.capacity}% · ${state.temp}°C`
              : "—"}
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="提示" childrenLayout="below">
            建议使用长边充电口进行充电（长边为全功能口，短边为 USB 2.0）。
          </Field>
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="屏幕方向">
        <PanelSectionRow>
          <ToggleField
            label="画面翻转（180°）"
            description="上下颠倒游戏画面；切换后会重启游戏模式，约几秒"
            checked={flipped}
            disabled={flipBusy || !state}
            onChange={onFlip}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <Field label="当前方向" childrenLayout="below">
            {!state
              ? "—"
              : `${flipped ? "已翻转（upside-down）" : "正立（upright）"}${
                  state.display?.stored ? "" : " · 使用设备默认"
                }`}
          </Field>
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}

export default definePlugin(() => ({
  name: "Direct Power",
  titleView: <>Direct Power</>,
  content: <Content />,
  icon: <FaBolt />,
}));
