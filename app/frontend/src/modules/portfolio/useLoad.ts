import { useEffect, useState } from "react";

interface LoadState<T> {
  key: string;
  data: T | null;
  failed: boolean;
}

/** key 가 바뀔 때마다 load 를 부른다. 늦게 온 예전 응답은 버린다. load 는 모듈 수준 함수여야 한다. */
export function useLoad<T, A>(load: (arg: A) => Promise<T>, arg: A) {
  const key = String(arg);
  const [state, setState] = useState<LoadState<T>>({ key, data: null, failed: false });

  useEffect(() => {
    let cancelled = false;
    load(arg)
      .then((data) => !cancelled && setState({ key, data, failed: false }))
      .catch(() => !cancelled && setState({ key, data: null, failed: true }));
    return () => {
      cancelled = true;
    };
  }, [load, arg, key]);

  const current = state.key === key;
  return { data: current ? state.data : null, failed: current && state.failed };
}
