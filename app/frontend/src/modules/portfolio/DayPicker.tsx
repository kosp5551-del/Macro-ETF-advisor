import { seoulToday, shiftDay } from "./calc";
import type { DayRange } from "./types";

interface Props {
  day: string;
  range: DayRange | null; // 기록이 하나도 없으면 null. 이때는 날짜를 고를 수 없다
  disabled?: boolean;
  onChange: (day: string) => void;
}

/** 첫 기록부터 오늘까지 날짜를 고른다. 고른 날에 실제 기록이 있는지도 보여준다. */
export default function DayPicker({ day, range, disabled = false, onChange }: Props) {
  if (!range) return null;
  const today = range.today ?? seoulToday();
  // 달력에 직접 입력한 값도 범위 안일 때만 쓴다 (지우면 빈 글자가 들어온다)
  const pick = (next: string) => {
    if (next >= range.first && next <= today) onChange(next);
  };
  return (
    <div className="pf-buttons" role="group" aria-label="날짜">
      <button disabled={disabled || day <= range.first} onClick={() => pick(shiftDay(day, -1))}>
        ◀ 전날
      </button>
      <input
        type="date"
        className="pf-day"
        aria-label="볼 날짜"
        value={day}
        min={range.first}
        max={today}
        disabled={disabled}
        onChange={(e) => pick(e.target.value)}
      />
      <button disabled={disabled || day >= today} onClick={() => pick(shiftDay(day, 1))}>
        다음날 ▶
      </button>
      <button disabled={disabled} aria-pressed={day === today} onClick={() => pick(today)}>
        오늘
      </button>
      <button
        disabled={disabled}
        aria-pressed={day === range.latest}
        onClick={() => pick(range.latest)}
      >
        최근 기록
      </button>
      <span className="note">
        {range.backfilled?.includes(day)
          ? "◐ 나중에 채운 기록"
          : range.recorded.includes(day)
            ? "● 기록 있음"
            : "○ 기록 없음"}
      </span>
    </div>
  );
}
