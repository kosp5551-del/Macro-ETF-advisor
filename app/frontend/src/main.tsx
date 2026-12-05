import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// 글꼴은 앱 안에 포함한다 (인터넷 연결 없이도 같은 모습). Pretendard, OFL-1.1 무료 글꼴.
// 네이버 증권 · 한국투자증권 · 뱅크샐러드가 쓰는 글꼴 (2026-11-26 각 사이트에서 확인).
// dynamic-subset 은 화면에 나온 글자 묶음만 불러온다.
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";

import App from "./App";
import "./app.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
