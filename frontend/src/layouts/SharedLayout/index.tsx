import { Outlet } from 'react-router-dom';

export default function SharedLayout() {
  return (
    <div style={{ minHeight: '100vh', background: '#f5f5f5' }}>
      <Outlet />
    </div>
  );
}
