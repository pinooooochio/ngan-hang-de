import Tex from "./Tex";

interface Props {
  instruction?: string;
  content: string;
  code?: string | null;
}

/** Đoạn văn dùng chung (đọc hiểu, điền từ): dòng hướng dẫn in nghiêng đậm, đoạn văn trong khung. */
export default function PassageView({ instruction, content, code }: Props) {
  return (
    <div className="passage">
      {instruction && (
        <div className="passage-instruction">
          <Tex source={instruction} inline />
        </div>
      )}
      <div className="passage-body">
        <Tex source={content} />
      </div>
      {code && <div className="passage-code muted small">Đoạn văn {code}</div>}
    </div>
  );
}
