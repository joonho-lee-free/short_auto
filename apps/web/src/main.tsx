import React from "react";
import ReactDOM from "react-dom/client";

import App from "./App";
import "./styles.css";
import { loadProjectFonts } from "./projectFonts";

// 🔤 프로젝트 폰트 폴더 글꼴을 화면에도 등록 (자막 미리보기가 영상과 같은 글꼴로)
void loadProjectFonts();

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
