import { Drawer } from "./Drawer";
import { Icon } from "./Icons";
import { useApp } from "../store";
import { AccountsPanel } from "./AccountsPanel";
import { useLayout } from "../layout";

export function OpsDrawer() {
  const { disconnect, connected } = useApp();
  const { drawerOpen, setDrawerOpen } = useLayout();

  return (
    <Drawer
      open={drawerOpen}
      onClose={() => setDrawerOpen(false)}
      title="设置"
      headerAction={
        <button
          type="button"
          aria-label="断开连接"
          title={connected ? "断开连接" : "已断开"}
          disabled={!connected}
          className="grid size-[30px] place-items-center rounded-md text-[var(--slate)] hover:bg-[var(--surface)] disabled:opacity-40"
          onClick={() => {
            setDrawerOpen(false);
            void disconnect();
          }}
        >
          <Icon name="power" size={16} />
        </button>
      }
    >
      <AccountsPanel />
    </Drawer>
  );
}
