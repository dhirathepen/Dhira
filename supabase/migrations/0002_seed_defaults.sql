insert into public.categories (slug, name, description, sort_order)
values
  ('wits', 'Wits', 'Short, clever pieces that play with ideas and language.', 1),
  ('book-notes', 'Book Notes', 'Notes from inside a work in progress.', 2)
on conflict (slug) do nothing;

insert into public.books (
  title,
  subtitle,
  introduction,
  synopsis,
  progress_percent,
  progress_note,
  status,
  release_date
)
select
  'The Book',
  'A work in progress',
  'Notes from inside a work in progress — the writing, the doubt, the discoveries, and everything that happens in between.',
  '',
  42,
  'First draft',
  'drafting',
  null
where not exists (select 1 from public.books);

insert into public.author_profile (
  id,
  name,
  pen_name,
  tagline,
  introduction,
  biography,
  writing_interests,
  personal_description,
  location,
  public_email,
  social_links
)
values (
  1,
  'Mohith',
  'Dhira',
  'A jack of all trades, master of none.',
  E'This is Mohith.\nA man with a billion dots scattered across the infinite sky of English stars, forever searching for constellations in words, meaning in silence, and stories in the ordinary.\n\nNot merely to master books, but to become a great storyteller; not simply to write words, but to leave something behind in them.\n\nWriting as Dhira.',
  '',
  '',
  '',
  '',
  null,
  '{}'::jsonb
)
on conflict (id) do nothing;
