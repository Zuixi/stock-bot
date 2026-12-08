import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Modal } from "antd";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/features/auth";
import { EntryForm } from "@/features/journal/components/EntryForm";
import "./stock-detail.css";

export function JournalEntryAction({ symbol }: { symbol: string }) {
  const { isAuthenticated } = useAuth();
  const queryClient = useQueryClient();
  const [recordedSymbol, setRecordedSymbol] = useState<string | null>(null);
  const [openSymbol, setOpenSymbol] = useState<string | null>(null);

  const recorded = recordedSymbol === symbol;
  const open = openSymbol === symbol;
  const setOpen = (next: boolean) => setOpenSymbol(next ? symbol : null);

  if (!isAuthenticated) {
    return (
      <Link className="journal-entry-action__link" to="/login" data-testid="journal-login-link">
        登录后记一笔
      </Link>
    );
  }

  if (recorded) {
    return (
      <Link className="journal-entry-action__link" to="/me?tab=journal" data-testid="journal-recorded-link">
        已记录 · 查看
      </Link>
    );
  }

  return (
    <>
      <Button size="small" data-testid="journal-entry-button" onClick={() => setOpen(true)}>
        记一笔
      </Button>
      <Modal
        title={`记一笔 · ${symbol}`}
        open={open}
        onCancel={() => setOpen(false)}
        footer={null}
        destroyOnClose
        maskClosable={false}
        width={640}
      >
        {open && (
          <EntryForm
            defaultSymbol={symbol}
            onCreated={() => {
              void queryClient.invalidateQueries({ queryKey: ["journal"] });
              setRecordedSymbol(symbol);
              setOpen(false);
            }}
          />
        )}
      </Modal>
    </>
  );
}
