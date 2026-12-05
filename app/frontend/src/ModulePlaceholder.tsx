import { useEffect, useState } from "react";

import { getJson, type ModuleStatus } from "./api";

// 모듈이 구현되기 전까지 보여주는 자리 표시. 어떤 키가 없어서 기능이 꺼져 있는지 알려준다.
export default function ModulePlaceholder({ moduleId }: { moduleId: string }) {
  const [status, setStatus] = useState<ModuleStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getJson<ModuleStatus>(`/api/${moduleId}/status`)
      .then((s) => !cancelled && setStatus(s))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [moduleId]);

  if (failed) return <p className="note">서버에서 상태를 가져오지 못했습니다.</p>;
  if (!status) return <p className="note">불러오는 중</p>;

  return (
    <section className="placeholder">
      <p className="note">이 화면은 아직 만들어지지 않았습니다. 아래는 기능별 준비 상태입니다.</p>
      <table>
        <thead>
          <tr>
            <th>기능</th>
            <th>상태</th>
            <th>.env 에 채워야 할 값</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(status.features).map(([name, f]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className={f.enabled ? "good" : ""}>{f.enabled ? "키 준비됨" : "키 없음"}</td>
              <td>
                <code>{f.missing.join(", ") || "없음"}</code>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        키 발급 방법은 <code>docs/SETUP.md</code> 에 있습니다.
      </p>
    </section>
  );
}
