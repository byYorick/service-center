import { SearchOutlined } from "@ant-design/icons";
import { Alert, Button, Empty, Input, List, Modal, Space, Spin, Typography } from "antd";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useGlobalSearch } from "@/api/hooks/useGlobalSearch";

const GROUPS = [
  ["orders", "Заказ-наряды"],
  ["parts", "Номенклатура"],
  ["equipment", "Оборудование"],
  ["locations", "Места хранения"],
] as const;

export function GlobalSearch() {
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const query = useGlobalSearch(term);
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        (e.code === "KeyK" || e.key.toLowerCase() === "k") &&
        !Array.from(document.querySelectorAll('[role="dialog"]')).some(
          (dialog) => dialog.getClientRects().length,
        )
      ) {
        e.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  const close = () => {
    setOpen(false);
    setTerm("");
  };
  return (
    <>
      <Button
        title="Поиск по сервису (Ctrl+K)"
        icon={<SearchOutlined />}
        onClick={() => setOpen(true)}
        aria-label="Поиск по сервису"
      >
        Поиск
      </Button>
      <Modal open={open} title="Поиск по сервису" footer={null} onCancel={close} destroyOnHidden>
        <Input.Search
          autoFocus
          allowClear
          aria-label="Запрос поиска"
          maxLength={100}
          placeholder="Номер, серийный номер, маркировка или ячейка"
          onChange={() => setTerm("")}
          onSearch={(value) => setTerm(value.trim())}
        />
        {query.isFetching && <Spin />}
        {query.error && <Alert type="error" message={getApiErrorDetail(query.error)} />}
        {term.length === 1 && (
          <Typography.Text type="secondary">Введите не менее двух символов</Typography.Text>
        )}
        {query.data && GROUPS.every(([key]) => query.data?.[key].length === 0) && (
          <Empty description="Совпадений нет" image={Empty.PRESENTED_IMAGE_SIMPLE} />
        )}
        {query.data &&
          GROUPS.map(([key, title]) => {
            const rows = query.data[key];
            return (
              rows.length > 0 && (
                <List
                  key={key}
                  size="small"
                  header={<Typography.Text strong>{title}</Typography.Text>}
                  dataSource={rows}
                  rowKey={(row) => row.url + row.id}
                  renderItem={(row) => (
                    <List.Item>
                      <Space wrap>
                        <Link to={row.url} onClick={close}>
                          {row.title}
                        </Link>
                        <Typography.Text type="secondary">{row.detail}</Typography.Text>
                      </Space>
                    </List.Item>
                  )}
                />
              )
            );
          })}
      </Modal>
    </>
  );
}
