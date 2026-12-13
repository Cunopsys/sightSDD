#!/bin/sh
# Fallback for hooks and CI before Python is available. Read only the generated
# [project] lang entry. Never execute configuration text.
case ${SDD_LANG-} in
  en|ru) hook_language=$SDD_LANG ;;
  *)
    hook_language=ru
    if [ -r sdd.toml ]; then
      in_project=no
      while IFS=" =	$(printf '\r')" read -r key value rest || [ -n "$key" ]; do
        case $key in
          "[project]") in_project=yes ;;
          "["*) in_project=no ;;
          lang)
            if [ "$in_project" = yes ]; then
              case ${value%%#*} in '"en"'|"'en'") hook_language=en ;; esac
              break
            fi ;;
        esac
      done < sdd.toml
    fi ;;
esac

sdd_english() { [ "$hook_language" = en ]; }
