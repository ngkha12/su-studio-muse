import { useEffect, useRef } from 'react';
import { XIcon } from '@phosphor-icons/react';

export function Modal({ title, close, children }) {
  const ref = useRef();
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => e.target === e.currentTarget && close()}
    >
      <div className="modal-content">
        <div className="row">
          <h2>{title}</h2>
          <button className="icon" aria-label="Đóng" onClick={close}>
            <XIcon />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
