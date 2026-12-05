import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// 개발 서버(npm run dev)에서는 API 요청을 백엔드(uv run app)로 넘긴다.
// 평소에는 npm run build 결과물(dist)을 백엔드가 직접 서빙한다.
const backend = "http://127.0.0.1:8010";

// npm run build:static 은 GitHub Pages 용이다. 서버 없이 상대 경로로 JSON 을 읽는다.
export default defineConfig(({ mode }) => ({
  base: mode === "static" ? "./" : "/",
  build: mode === "static" ? { outDir: "dist-static" } : undefined,
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    proxy: { "/api": backend, "/health": backend },
  },
}));
