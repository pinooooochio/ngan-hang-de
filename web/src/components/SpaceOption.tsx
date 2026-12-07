import type { SpaceSize } from "../api";

export const SPACE_SIZES: { value: SpaceSize; label: string; hint: string }[] = [
  { value: "it", label: "Ít", hint: "trắc nghiệm 2,5 cm, đúng/sai 3,5 cm, trả lời ngắn 3 cm, tự luận 6 cm" },
  { value: "vua", label: "Vừa", hint: "trắc nghiệm 3,5 cm, đúng/sai 5 cm, trả lời ngắn 4 cm, tự luận 9 cm" },
  { value: "nhieu", label: "Nhiều", hint: "trắc nghiệm 5 cm, đúng/sai 7 cm, trả lời ngắn 6 cm, tự luận 12 cm" },
];

interface Props {
  value: SpaceSize | null;
  onChange: (v: SpaceSize | null) => void;
  label: string;
  disabled?: boolean;
}

/** Ô tick thêm khoảng chữa bài (dòng kẻ chấm) sau mỗi câu, kèm mức độ cao. */
export default function SpaceOption({ value, onChange, label, disabled }: Props) {
  const size = SPACE_SIZES.find((s) => s.value === value);
  return (
    <span className="space-option">
      <label className="inline">
        <input type="checkbox" checked={!!value} disabled={disabled} onChange={(e) => onChange(e.target.checked ? "vua" : null)} /> {label}
      </label>
      {value && (
        <label className="inline">
          Độ cao{" "}
          <select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as SpaceSize)} title={size?.hint}>
            {SPACE_SIZES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      )}
      {size && <span className="muted small">{size.hint}</span>}
    </span>
  );
}
