import { useState } from 'react';
import { ArrowRight, BookOpen, Eye, EyeOff, LockKeyhole, UserRound } from 'lucide-react';
import { BackendError, toFriendlyMessage } from '../../api/backendClient';
import { Companion, Cover } from './Artwork';
import { notifyAccountChange } from './account';
import { authenticate } from './api';

export function SignIn({
  onSignedIn,
  original,
}: {
  onSignedIn: (alias: string) => void;
  original: () => void;
}) {
  const [register, setRegister] = useState(false);
  const [visible, setVisible] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState('');
  const [remember, setRemember] = useState(true);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const fields = new FormData(event.currentTarget);
    const alias = String(fields.get('alias')).trim(),
      password = String(fields.get('password'));
    if (!/^[A-Za-z0-9_\-\u4e00-\u9fff]{2,24}$/.test(alias))
      return setMessage('学习名请使用 2 到 24 个汉字、字母、数字、短横线或下划线。');
    if (!password.trim() || password.length < 8) return setMessage('密码至少 8 位，不能全是空格。');
    setPending(true);
    setMessage('');
    try {
      const result = await authenticate(register, alias, password, remember);
      notifyAccountChange();
      onSignedIn(result.alias);
    } catch (err) {
      const code = err instanceof BackendError ? err.status : 0;
      setMessage(
        code === 401
          ? '学习名或密码有误，请再试一次。'
          : code === 409
            ? '这个学习名已被使用，请登录或换一个。'
            : code === 403
              ? '请从本机或 HTTPS 课堂页面登录。'
              : toFriendlyMessage(err),
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="class-login">
      <div className="login-card">
        <section className="login-art">
          <div className="login-intro">
            <div className="class-eyebrow">
              <span className="dash" />
              ENGLISH WORKSHOP
            </div>
            <h1>
              和悟空一起
              <br />
              探索英语世界<span>。</span>
            </h1>
            <p>选一本教材，从你想学的章节出发。</p>
          </div>
          <div className="login-campus">
            <Cover track="speaking" />
            <Companion />
          </div>
        </section>
        <form className="login-form" onSubmit={(e) => void submit(e)}>
          <h2>{register ? '创建学习账号' : '学生登录'}</h2>
          <p>{register ? '用一个好记的昵称，无需填写真实姓名。' : '登录后，你的教材和学习进度都在这里。'}</p>
          <div className="login-field">
            <label htmlFor="learner-name">学习名</label>
            <div>
              <UserRound size={19} />
              <input
                id="learner-name"
                name="alias"
                autoComplete="username"
                placeholder={register ? '2–24 位昵称' : '请输入学习名'}
                required
                maxLength={24}
                disabled={pending}
              />
            </div>
          </div>
          <div className="login-field">
            <label htmlFor="learner-password">密码</label>
            <div>
              <LockKeyhole size={18} />
              <input
                id="learner-password"
                name="password"
                autoComplete={register ? 'new-password' : 'current-password'}
                type={visible ? 'text' : 'password'}
                placeholder={register ? '至少 8 位' : '请输入密码'}
                required
                maxLength={128}
                disabled={pending}
              />
              <button
                className="class-icon"
                type="button"
                title={visible ? '隐藏密码' : '显示密码'}
                aria-label={visible ? '隐藏密码' : '显示密码'}
                onClick={() => setVisible(!visible)}
              >
                {visible ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </div>
          <label className="class-toggle">
            <input
              type="checkbox"
              checked={remember}
              disabled={pending}
              onChange={(e) => setRemember(e.target.checked)}
            />
            在我的设备上保持登录 30 天
          </label>
          {message && (
            <div role="alert" className="class-alert">
              {message}
            </div>
          )}
          <button type="submit" disabled={pending} className="class-primary wide">
            {pending ? '请稍候…' : register ? '创建并进入书架' : '登录并进入书架'}
            <ArrowRight size={19} />
          </button>
          <div className="login-switch">
            {register ? '已有学习账号？' : '第一次使用？'}
            <button
              type="button"
              className="class-link"
              disabled={pending}
              onClick={() => {
                setRegister(!register);
                setMessage('');
                setVisible(false);
              }}
            >
              {register ? '返回登录' : '创建学习账号'}
            </button>
          </div>
        </form>
      </div>
      <div className="login-demo">
        <button type="button" className="class-link" onClick={original}>
          <BookOpen size={16} />
          体验原版课堂
        </button>
        <span>原版课堂使用本机原有记录，与学习账号分开保存。</span>
      </div>
    </main>
  );
}
